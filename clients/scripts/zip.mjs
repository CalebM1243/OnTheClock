// A small, dependency-free zip writer for packaging the extension: the same files
// always make the same bytes (sorted names, a fixed date, no extra fields), so a
// package can be rebuilt and compared. Deflates each file, unless storing it is smaller.
import { crc32, deflateRawSync } from "node:zlib";

// 1980-01-01 00:00, the zip format's earliest date: a fixed date makes the bytes depend
// on the files alone.
const DOS_DATE = 0x0021;
const DOS_TIME = 0x0000;
const UTF8_NAMES = 0x0800;
const MAX_ENTRIES = 0xffff;
const MAX_BYTES = 0xffffffff;

/**
 * Zip `files` (name -> contents). Names use "/" and must be relative and plain.
 * @param {Map<string, Uint8Array>} files
 * @returns {Buffer}
 */
export function zip(files) {
    if (files.size > MAX_ENTRIES) throw new Error("too many files for a plain zip");
    const names = [...files.keys()].sort();
    const locals = [];
    const centrals = [];
    let offset = 0;
    for (const name of names) {
        checkName(name);
        const data = Buffer.from(files.get(name));
        const packed = deflateRawSync(data, { level: 9 });
        const stored = packed.length >= data.length;
        const body = stored ? data : packed;
        if (data.length > MAX_BYTES || offset > MAX_BYTES)
            throw new Error("too big for a plain zip");
        const fields = {
            method: stored ? 0 : 8,
            crc: crc32(data),
            packedSize: body.length,
            size: data.length,
            name: Buffer.from(name, "utf8"),
        };
        const local = header(0x04034b50, fields, null);
        locals.push(local, body);
        centrals.push(header(0x02014b50, fields, offset));
        offset += local.length + body.length;
    }
    const central = Buffer.concat(centrals);
    const end = Buffer.alloc(22);
    end.writeUInt32LE(0x06054b50, 0);
    end.writeUInt16LE(names.length, 8);
    end.writeUInt16LE(names.length, 10);
    end.writeUInt32LE(central.length, 12);
    end.writeUInt32LE(offset, 16);
    return Buffer.concat([...locals, central, end]);
}

/** A local file header (`offset` null) or a central directory one. */
function header(signature, fields, offset) {
    const central = offset !== null;
    const out = Buffer.alloc((central ? 46 : 30) + fields.name.length);
    let at = 0;
    const u16 = (value) => {
        out.writeUInt16LE(value, at);
        at += 2;
    };
    const u32 = (value) => {
        out.writeUInt32LE(value >>> 0, at);
        at += 4;
    };
    u32(signature);
    if (central) u16(20); // made by: version 2.0
    u16(20); // needed to extract: version 2.0
    u16(UTF8_NAMES);
    u16(fields.method);
    u16(DOS_TIME);
    u16(DOS_DATE);
    u32(fields.crc);
    u32(fields.packedSize);
    u32(fields.size);
    u16(fields.name.length);
    u16(0); // extra field length
    if (central) {
        u16(0); // comment length
        u16(0); // disk number
        u16(0); // internal attributes
        u32(0); // external attributes
        u32(offset);
    }
    fields.name.copy(out, at);
    return out;
}

/** Refuse a name that could land outside the folder it is unpacked into. */
function checkName(name) {
    if (
        name === "" ||
        name.startsWith("/") ||
        name.includes("\\") ||
        name.split("/").some((part) => part === "" || part === "." || part === "..")
    ) {
        throw new Error(`not a plain relative name: ${JSON.stringify(name)}`);
    }
}
