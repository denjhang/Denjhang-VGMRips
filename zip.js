// Classic single-disk ZIP, with a bounded reader shared by Files and same-origin HTTP.
// The catalogue pins the uncompressed VGM, so a repacked VGZ can still be played.
const MIB = 1024 ** 2;
const MAX_TRACK = 32 * MIB;
const MAX_MEMBER = 33 * MIB;

function check(value, message = 'Unsupported or damaged ZIP directory') {
  if (!value) throw new Error(message);
}

function view(data) {
  return new DataView(data.buffer, data.byteOffset, data.byteLength);
}

async function collect(stream, limit) {
  const reader = stream.getReader();
  const parts = [];
  let length = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.length;
      if (length > limit) {
        await reader.cancel();
        throw new Error('Track exceeds the size limit');
      }
      parts.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const part of parts) {
    bytes.set(part, offset);
    offset += part.length;
  }
  return bytes;
}

function inflate(bytes, format, limit) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream(format));
  return collect(stream, limit);
}

async function directory(size, read) {
  // Most archives have no comment. Avoid a 64 KiB speculative read in this case.
  check(Number.isInteger(size) && size >= 22 && size <= 0xffffffff);
  let tail = await read(size - 22, 22);
  if (view(tail).getUint32(0, true) !== 0x06054b50 || view(tail).getUint16(20, true)) {
    const length = Math.min(size, 22 + 0xffff);
    tail = await read(size - length, length);
  }
  const end = view(tail);
  for (let i = tail.length - 22; i >= 0; i--) {
    if (end.getUint32(i, true) !== 0x06054b50 || i + 22 + end.getUint16(i + 20, true) !== tail.length) continue;
    const count = end.getUint16(i + 10, true);
    const length = end.getUint32(i + 12, true);
    const offset = end.getUint32(i + 16, true);
    check(!end.getUint32(i + 4, true) && end.getUint16(i + 8, true) === count);
    check(count > 0 && count <= 4096 && length >= count * 46 && length <= 4 * MIB);
    check(offset + length === size - tail.length + i);
    return { count, offset, data: await read(offset, length) };
  }
  throw new Error('ZIP directory not found');
}

function findMember({ count, data }, name) {
  const dir = view(data);
  let offset = 0;
  let found;
  for (let i = 0; i < count; i++) {
    check(offset + 46 <= data.length && dir.getUint32(offset, true) === 0x02014b50);
    const length = dir.getUint16(offset + 28, true);
    const next = offset + 46 + length + dir.getUint16(offset + 30, true) + dir.getUint16(offset + 32, true);
    check(next <= data.length && !dir.getUint16(offset + 34, true));
    if (length === name.length && name.every((byte, j) => data[offset + 46 + j] === byte)) {
      check(!found, 'Duplicate track names in ZIP');
      found = {
        flags: dir.getUint16(offset + 8, true),
        method: dir.getUint16(offset + 10, true),
        compressed: dir.getUint32(offset + 20, true),
        length: dir.getUint32(offset + 24, true),
        start: dir.getUint32(offset + 42, true)
      };
    }
    offset = next;
  }
  check(offset === data.length);
  check(found, 'Track not found. Check the pack and version.');
  return found;
}

async function extract(size, read, member, sha256, original) {
  check(/\.vg[zm]$/i.test(member) && /^[a-f0-9]{64}$/.test(sha256), 'Incomplete track index');
  const name = new TextEncoder().encode(member);
  const dir = await directory(size, read);
  const { flags, method, compressed, length, start } = findMember(dir, name);
  check(!(flags & ~0x080e) && (method === 0 || method === 8), 'Unsupported ZIP compression or encryption');
  check(compressed > 0 && compressed <= MAX_MEMBER && length > 0 && length <= MAX_MEMBER, 'Invalid track size');
  check(start + 30 + name.length <= dir.offset);
  const header = await read(start, 30 + name.length);
  const local = view(header);
  check(local.getUint32(0, true) === 0x04034b50 && local.getUint16(6, true) === flags);
  check(local.getUint16(8, true) === method && local.getUint16(26, true) === name.length);
  check(name.every((byte, i) => header[30 + i] === byte));
  const body = start + header.length + local.getUint16(28, true);
  check(body + compressed <= dir.offset);
  let bytes = await read(body, compressed);
  if (method === 8) bytes = await inflate(bytes, 'deflate-raw', length);
  check(bytes.length === length, 'ZIP entry size mismatch');
  const decoded = await decode(bytes, sha256);
  return original ? bytes : decoded;
}

// Some site copies factor repeated data beyond gzip's 32 KiB window.
// The four streams hold literal lengths, match lengths, distances and literals.
// The release ZIP and the fallback addresses always carry standard VGZ.
function unpackTrack(data, delta) {
  const invalid = 'Invalid packed track';
  const header = { pos: 0, end: data.length };
  function number(cursor) {
    let n = 0;
    for (let shift = 0; shift <= 21; shift += 7) {
      check(cursor.pos < cursor.end, invalid);
      const b = data[cursor.pos++];
      n += (b & 127) << shift;
      if (b < 128) return n;
    }
    throw new Error(invalid);
  }
  const size = number(header);
  check(size >= 64 && size <= MAX_TRACK && delta <= 1, invalid);
  const lengths = number(header), matches = number(header), distances = number(header);
  const l = { pos: header.pos, end: header.pos + lengths };
  const m = { pos: l.end, end: l.end + matches };
  const d = { pos: m.end, end: m.end + distances };
  let src = d.end, dst = 0;
  check(src <= data.length, invalid);
  const out = new Uint8Array(size);
  while (l.pos < l.end) {
    const n = number(l);
    check(src + n <= data.length && dst + n <= size, invalid);
    out.set(data.subarray(src, src + n), dst);
    dst += n;
    src += n;
    if (l.pos === l.end) break;
    const count = number(m), back = number(d);
    check(count >= 8 && dst + count <= size && back >= 1 && back <= dst, invalid);
    // Long matches can overlap their source.
    for (let stop = dst + count; dst < stop; dst++) out[dst] = out[dst - back];
  }
  check(src === data.length && dst === size && m.pos === m.end && d.pos === d.end, invalid);
  if (delta) {
    const v = view(out), block = 52 + v.getUint32(52, true);
    check(block + 7 <= size && out[block] === 0x67 && out[block+1] === 0x66 && out[block+2] === 0, invalid);
    const end = block + 7 + v.getUint32(block + 3, true);
    check(end <= size, invalid);
    for (let i = block + 8; i < end; i++) out[i] += out[i - 1];
  }
  return out;
}

async function decode(bytes, sha256) {
  if (bytes.length > 6 && view(bytes).getUint32(0) === 0x56504b31) {
    bytes = unpackTrack(await inflate(bytes.subarray(5), 'gzip', MAX_MEMBER), bytes[4]);
  }
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) bytes = await inflate(bytes, 'gzip', MAX_TRACK);
  const vgm = view(bytes);
  check(bytes.length >= 64 && bytes.length <= MAX_TRACK && vgm.getUint32(0, false) === 0x56676d20 &&
    vgm.getUint32(4, true) === bytes.length - 4, 'Invalid VGM file');
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  const actual = Array.from(digest, b => b.toString(16).padStart(2, '0')).join('');
  check(actual === sha256, 'Track checksum mismatch. Check the pack version.');
  return bytes;
}

export async function readVgm(blob, sha256) {
  check(/^[a-f0-9]{64}$/.test(sha256), 'Incomplete track index');
  check(blob.size > 0 && blob.size <= MAX_MEMBER, 'Invalid track size');
  return decode(new Uint8Array(await blob.arrayBuffer()), sha256);
}

export function readTrack(blob, member, sha256, {original = false} = {}) {
  const read = async (start, length) => new Uint8Array(await blob.slice(start, start + length).arrayBuffer());
  return extract(blob.size, read, member, sha256, original);
}

export function readRangeTrack(url, size, member, sha256, {original = false, signal} = {}) {
  const source = new URL(url, location.href);
  check(source.origin === location.origin, 'ZIP files must have the same origin');
  async function read(start, length) {
    const range = start + '-' + (start + length - 1);
    const response = await fetch(source, {
      mode: 'same-origin', redirect: 'error', signal, headers: { Range: 'bytes=' + range }
    });
    if (response.status !== 206 || response.headers.get('Content-Range') !== 'bytes ' + range + '/' + size) {
      await response.body?.cancel();
      throw new Error('Server does not support exact byte ranges');
    }
    const data = await collect(response.body, length);
    check(data.length === length, 'Incomplete byte range');
    return data;
  }
  return extract(size, read, member, sha256, original);
}
