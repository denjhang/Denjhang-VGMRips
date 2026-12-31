/* Trace Ridge Racer 64 ABI1 voice events while rendering the user's USF.
 * Build with the local static lazyusf2 library and --wrap=alist_process.
 * stdin: size + library section, size + song section (little-endian).
 * stdout: the native stereo mix. The second argument is an event file. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include "usf/usf.h"
#include "rsp_hle/memory.h"
#include "rsp_hle/alist.h"

static void fail(const char *text) {
    fprintf(stderr, "%s\n", text);
    exit(EXIT_FAILURE);
}

static FILE *events;
static unsigned frame, tasks, block, book, pitch, sample, flags, envs, resamples;
static acmd_callback_t loadbook, resample, envmix, interleave, adpcm;

static void get_book(struct hle_t *h, uint32_t op, uint32_t arg) {
    book = arg & 0xffffff;
    loadbook(h, op, arg);
}

static void get_adpcm(struct hle_t *h, uint32_t op, uint32_t arg) {
    sample = arg & 0xffffff;
    flags = (op >> 16) & 255;
    adpcm(h, op, arg);
}

static void get_resample(struct hle_t *h, uint32_t op, uint32_t arg) {
    pitch = (op & 65535);
    flags |= (op >> 8) & 0xff00;
    ++resamples;
    resample(h, op, arg);
}

static void get_env(struct hle_t *h, uint32_t op, uint32_t arg) {
    const unsigned left = 0x5c0 + 0x440;
    unsigned count = h->alist_audio.count / 2;
    unsigned offset = (h->alist_audio.out - left) / 2;
    uint32_t row[] = {
        frame + offset, count, book, sample, pitch, arg & 0xffffff,
        flags | (op & 0xff0000), (uint16_t)h->alist_audio.dry, (uint16_t)h->alist_audio.wet,
        (uint16_t)h->alist_audio.vol[0], (uint16_t)h->alist_audio.vol[1],
        (uint16_t)h->alist_audio.target[0], (uint16_t)h->alist_audio.target[1],
        h->alist_audio.rate[0], h->alist_audio.rate[1], block
    };
    if (fwrite(row, sizeof row, 1, events) != 1) fail("event write failed");
    ++envs;
    flags = 0;
    envmix(h, op, arg);
}

static void get_interleave(struct hle_t *h, uint32_t op, uint32_t arg) {
    if (arg != 0x04400580) fail("unexpected interleave buffers");
    frame += h->alist_audio.count / 2;
    ++block;
    interleave(h, op, arg);
}

void __real_alist_process(struct hle_t *, const acmd_callback_t [], unsigned);
void __wrap_alist_process(struct hle_t *h, const acmd_callback_t ops[], unsigned count) {
    if (count != 16 || *dram_u32(h, *dmem_u32(h, TASK_UCODE_DATA)+0x28) != 0x1e24138c)
        fail("expected ABI1");
    acmd_callback_t copy[16];
    for (unsigned i=0; i<16; ++i) copy[i] = ops[i];
    adpcm = ops[1]; copy[1] = get_adpcm;
    envmix = ops[3]; copy[3] = get_env;
    resample = ops[5]; copy[5] = get_resample;
    loadbook = ops[11]; copy[11] = get_book;
    interleave = ops[13]; copy[13] = get_interleave;
    ++tasks;
    __real_alist_process(h, copy, count);
}

int main(int argc, char **argv) {
    if (argc != 3 || !(events = fopen(argv[2], "wb"))) return 2;
    long frames = strtol(argv[1], NULL, 10);
    if (frames <= 0 || frames > 22047 * 600) return 2;
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    void *state = malloc(usf_get_state_size());
    if (!state) fail("out of memory");
    usf_clear(state);
    usf_set_hle_audio(state, 1);
    for (int i=0; i<2; ++i) {
        uint32_t size;
        if (fread(&size, 4, 1, stdin) != 1 || size > 64 * 1024 * 1024) fail("bad section size");
        unsigned char *data = malloc(size);
        if (!data || fread(data, 1, size, stdin) != size || usf_upload_section(state, data, size))
            fail("bad USF section");
        free(data);
    }
    int rate = 0;
    int16_t *audio = malloc((size_t)frames * 4);
    if (!audio) fail("out of memory");
    const char *err = usf_render(state, NULL, 0, &rate);
    if (!err) err = usf_render(state, audio, frames, &rate);
    if (err) fail(err);
    if (rate != 22047 || !tasks || !block || !envs || envs != resamples)
        fail("unexpected native audio or voice count");
    if (fwrite(audio, 4, frames, stdout) != (size_t)frames) fail("output error");
    fprintf(stderr, "%u ABI1 tasks, %u blocks, %u frames, %u events, %ld stereo AI frames at %d Hz\n",
            tasks, block, frame, envs, frames, rate);
    usf_shutdown(state);
    if (fclose(events)) fail("event close failed");
    free(audio);
    free(state);
    return 0;
}
