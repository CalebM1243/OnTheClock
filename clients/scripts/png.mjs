// A minimal PNG writer and reader for the extension's icons and the store pictures:
// 8-bit RGBA, no filters, one zlib stream. The same pixels always make the same bytes
// (fixed compression level, no timestamps), so the icons can be checked in and a test
// can rebuild them and compare.
import { crc32, deflateSync, inflateSync } from "node:zlib";

const SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

function chunk(type, data) {
    const length = Buffer.alloc(4);
    length.writeUInt32BE(data.length);
    const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(body));
    return Buffer.concat([length, body, crc]);
}

/** `rgba`: width * height * 4 bytes, rows top to bottom. */
export function encodePng(width, height, rgba) {
    if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1)
        throw new Error("a PNG needs a positive whole width and height");
    if (rgba.length !== width * height * 4) throw new Error("pixel data has the wrong size");
    const header = Buffer.alloc(13);
    header.writeUInt32BE(width, 0);
    header.writeUInt32BE(height, 4);
    header[8] = 8; // bits per channel
    header[9] = 6; // RGBA
    const rows = Buffer.alloc((width * 4 + 1) * height);
    for (let y = 0; y < height; y += 1) {
        const at = y * (width * 4 + 1);
        rows[at] = 0; // filter: none
        Buffer.from(rgba.buffer, rgba.byteOffset + y * width * 4, width * 4).copy(rows, at + 1);
    }
    return Buffer.concat([
        SIGNATURE,
        chunk("IHDR", header),
        chunk("IDAT", deflateSync(rows, { level: 9 })),
        chunk("IEND", Buffer.alloc(0)),
    ]);
}

/** Width and height of a PNG, and its pixels when it is 8-bit RGBA without filters
 * (as `encodePng` writes them); throws on anything that isn't a PNG. */
export function readPng(bytes) {
    if (bytes.length < 33 || !bytes.subarray(0, 8).equals(SIGNATURE)) throw new Error("not a PNG");
    if (bytes.toString("ascii", 12, 16) !== "IHDR") throw new Error("a PNG starts with IHDR");
    const width = bytes.readUInt32BE(16);
    const height = bytes.readUInt32BE(20);
    const kind = { bits: bytes[24], color: bytes[25] };
    let at = 8;
    const data = [];
    while (at + 12 <= bytes.length) {
        const length = bytes.readUInt32BE(at);
        const type = bytes.toString("ascii", at + 4, at + 8);
        const body = bytes.subarray(at + 8, at + 8 + length);
        if (crc32(bytes.subarray(at + 4, at + 8 + length)) !== bytes.readUInt32BE(at + 8 + length))
            throw new Error(`bad CRC in ${type}`);
        if (type === "IDAT") data.push(body);
        at += 12 + length;
    }
    let rgba = null;
    if (kind.bits === 8 && kind.color === 6) {
        const rows = inflateSync(Buffer.concat(data));
        if (
            rows.length === (width * 4 + 1) * height &&
            rows.every((_, i) => i % (width * 4 + 1) !== 0 || rows[i] === 0)
        ) {
            rgba = Buffer.alloc(width * height * 4);
            for (let y = 0; y < height; y += 1)
                rows.copy(rgba, y * width * 4, y * (width * 4 + 1) + 1, (y + 1) * (width * 4 + 1));
        }
    }
    return { width, height, ...kind, rgba };
}
