/**
 * MessagePack codec for the gateway's binary WebSocket frames.
 *
 * The backend gateway speaks MessagePack, not JSON, for every frame in both
 * directions. There is no JSON fallback — a non-binary client frame gets a
 * `_system/error` reply on the backend, not a decode attempt.
 */

import {decode, encode} from '@msgpack/msgpack';

import type {WsClientFrame, WsServerFrame} from './types';

/** Encode a client frame to a MessagePack binary `ArrayBuffer`. */
export function encodeFrame(frame: WsClientFrame): ArrayBuffer {
    const encoded = encode(frame);
    return encoded.buffer.slice(encoded.byteOffset, encoded.byteOffset + encoded.byteLength) as ArrayBuffer;
}

/**
 * Decode a server frame. Accepts `ArrayBuffer` (the normal case — set
 * `ws.binaryType = 'arraybuffer'` before frames arrive, see `manager.ts`)
 * and defensively handles `Blob` in case a host's WebSocket polyfill
 * delivers one anyway.
 */
export function decodeFrame(data: ArrayBuffer | Blob): WsServerFrame | Promise<WsServerFrame> {
    if (data instanceof Blob) {
        return data.arrayBuffer().then((buf) => decode(new Uint8Array(buf)) as WsServerFrame);
    }
    return decode(new Uint8Array(data)) as WsServerFrame;
}
