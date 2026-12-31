/* Capture n_audio before the room effect. Link with lazyusf2 and
 * -Wl,--wrap=alist_process. The N64 task still runs unmodified. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include "usf/usf.h"
#include "rsp_hle/memory.h"
#include "rsp_hle/alist.h"

enum { BLOCK = 184, LEFT = 0x9d0, RIGHT = 0xb40, SEND = 0xcb0 };
static const int16_t gains[] = {
    -9597, 23170, -9830, 9830, -3276, 3276, 16383,
    -3276, 3276, 16383, 8000, 32767, 32767
};
static acmd_callback_t mix, interleave;
static unsigned mixes, blocks;
/* L, R, post-fold mono input, wet return, final L/R before DMA. */
static int16_t bus[BLOCK][6];
static FILE *events;
static acmd_callback_t load_book, resample, envmix;
static uint32_t row[32], book;

static void fail(const char *why) {
    fprintf(stderr, "Block %u, mix %u: %s\n", blocks, mixes, why);
    exit(1);
}

static void capture_book(struct hle_t *h, uint32_t op, uint32_t arg) {
    book = arg & 0xffffff;
    load_book(h, op, arg);
}

static void capture_resample(struct hle_t *h, uint32_t op, uint32_t arg) {
    unsigned pos = (0x4f0 + ((arg >> 2) & 0xfff)) >> 1;
    int16_t *audio = (int16_t *)h->alist_buffer;
    row[0] = blocks;
    row[1] = op & 0xffffff;
    row[2] = book;
    row[3] = (arg >> 14) & 65535;
    row[4] = arg >> 30;
    row[5] = (row[4] & 1) ? 0 : *dram_u16(h, row[1] + 8);
    for (unsigned j = 0; j < 32; j++) {
        int16_t sample = audio[(pos + j) ^ S];
        memcpy((uint8_t *)(row + 16) + 2*j, &sample, 2);
    }
    resample(h, op, arg);
}

static void capture_env(struct hle_t *h, uint32_t op, uint32_t arg) {
    const uint8_t *e = h->dram + (arg & 0xffffff);
    row[6] = arg & 0xffffff;
    row[7] = (op >> 16) & 1;
    if (row[7]) {
        row[8] = (uint32_t)h->alist_naudio.vol[0] << 16;
        row[9] = op << 16;
    } else memcpy(row+8, e+32, 8);
    envmix(h, op, arg);
    memcpy(row+10, e+32, 8);
    memcpy(row+12, e, 8);
    for (int j=0; j<2; j++) row[12+j] = (int16_t)row[12+j];
    int16_t *source = (int16_t *)(h->alist_buffer + 0x4f0);
    unsigned long long energy = 0;
    for (unsigned i=0; i<BLOCK; i++) energy += source[i]*source[i];
    row[14] = energy/BLOCK;
    row[15] = *dram_u16(h, row[1] + 8);
    if (fwrite(row, sizeof(row), 1, events) != 1) fail("event capture error");
}

static void read_bus(struct hle_t *h, unsigned addr, unsigned channel) {
    const int16_t *samples = (const int16_t *)(h->alist_buffer + addr);
    for (unsigned i = 0; i < BLOCK; i++) bus[i][channel] = samples[i ^ S];
}

static void capture_mix(struct hle_t *h, uint32_t op, uint32_t arg) {
    if (mixes >= 13 || (int16_t)op != gains[mixes]) fail("unknown effect program");
    if (!mixes) {
        read_bus(h, LEFT, 0);
        read_bus(h, RIGHT, 1);
    }
    mix(h, op, arg);
    if (++mixes == 2) read_bus(h, SEND, 2);
}

static void capture_output(struct hle_t *h, uint32_t op, uint32_t arg) {
    if (mixes != 13) fail("incomplete effect program");
    read_bus(h, SEND, 3);
    read_bus(h, LEFT, 4);
    read_bus(h, RIGHT, 5);
    if (fwrite(bus, sizeof(bus), 1, stdout) != 1) fail("output error");
    mixes = 0;
    blocks++;
    interleave(h, op, arg);
}

void __real_alist_process(struct hle_t *, const acmd_callback_t[], unsigned);
void __wrap_alist_process(struct hle_t *h, const acmd_callback_t ops[], unsigned count) {
    if (count != 16 || *dram_u32(h, *dmem_u32(h, TASK_UCODE_DATA) + 16) != 0x127c)
        fail("expected Ogre Battle 64 n_audio");
    acmd_callback_t traced[16];
    for (unsigned i = 0; i < count; i++) traced[i] = ops[i];
    mix = ops[12];
    interleave = ops[13];
    traced[12] = capture_mix;
    traced[13] = capture_output;
    if (events) {
        load_book = ops[11];
        resample = ops[5];
        envmix = ops[3];
        traced[11] = capture_book;
        traced[5] = capture_resample;
        traced[3] = capture_env;
    }
    __real_alist_process(h, traced, count);
}

int main(int argc, char **argv) {
    if (argc != 2 && argc != 3) return 2;
    if (argc == 3 && !(events = fopen(argv[2], "wb"))) return 2;
    long frames = strtol(argv[1], NULL, 10);
    if (frames <= 0 || frames > 32006 * 600) return 2;
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    void *state = malloc(usf_get_state_size());
    if (!state) fail("out of memory");
    usf_clear(state);
    usf_set_hle_audio(state, 1);
    for (int i = 0; i < 2; i++) {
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
    if (rate != 32006 || !blocks || mixes) fail("unexpected native audio format");
    /* Keep the actual AI output for alignment and independent verification. */
    if (fwrite(audio, 4, frames, stdout) != (size_t)frames) fail("output error");
    fprintf(stderr, "%u RSP blocks, %ld stereo AI frames at %d Hz\n", blocks, frames, rate);
    usf_shutdown(state);
    if (events && fclose(events)) fail("event file error");
    free(audio);
    free(state);
    return 0;
}
