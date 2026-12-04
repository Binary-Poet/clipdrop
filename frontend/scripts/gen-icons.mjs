#!/usr/bin/env node
/**
 * 生成 ClipDrop 图标，只使用 Node 内置模块（node:zlib / node:fs / node:path）。
 *
 * 输出：
 *   public/icons/icon-512.png
 *   public/icons/icon-192.png
 *   public/icons/icon-maskable-512.png
 *   public/icons/apple-touch-icon.png
 *   public/favicon.svg
 *
 * 生成后会重新读取每个 PNG，校验签名、CRC、尺寸与像素（背景色 / 标记色 / 圆角透明）。
 * 用法：node scripts/gen-icons.mjs
 */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { deflateSync, inflateSync } from 'node:zlib';

const HERE = dirname(fileURLToPath(import.meta.url));
const PUBLIC_DIR = join(HERE, '..', 'public');
const ICON_DIR = join(PUBLIC_DIR, 'icons');

const DESIGN = 512; // 设计坐标系边长
const CORNER_RADIUS = 112;
const SSAA = 4; // 每像素 4×4 超采样
const GREEN = [185, 243, 107]; // #B9F36B
const BLACK = [0, 0, 0];

/** 标记几何（设计坐标系，中心 256,256）：箭杆 + 箭头 + 托盘，线段带圆头 */
const MARK = [
  { ax: 256, ay: 132, bx: 256, by: 300, r: 26 },
  { ax: 184, ay: 228, bx: 256, by: 300, r: 26 },
  { ax: 328, ay: 228, bx: 256, by: 300, r: 26 },
  { ax: 150, ay: 386, bx: 362, by: 386, r: 20 },
];

const TARGETS = [
  { file: 'icon-512.png', size: 512, scale: 0.88, rounded: true },
  { file: 'icon-192.png', size: 192, scale: 0.88, rounded: true },
  { file: 'icon-maskable-512.png', size: 512, scale: 0.72, rounded: false },
  { file: 'apple-touch-icon.png', size: 180, scale: 0.88, rounded: true },
];

function sdSegment(px, py, ax, ay, bx, by, r) {
  const pax = px - ax;
  const pay = py - ay;
  const bax = bx - ax;
  const bay = by - ay;
  const h = Math.min(1, Math.max(0, (pax * bax + pay * bay) / (bax * bax + bay * bay)));
  return Math.hypot(pax - bax * h, pay - bay * h) - r;
}

function sdRoundRect(px, py, half, radius) {
  const qx = Math.abs(px - DESIGN / 2) - (half - radius);
  const qy = Math.abs(py - DESIGN / 2) - (half - radius);
  return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - radius;
}

function insideMark(px, py, scale) {
  const x = (px - DESIGN / 2) / scale + DESIGN / 2;
  const y = (py - DESIGN / 2) / scale + DESIGN / 2;
  for (const segment of MARK) {
    if (sdSegment(x, y, segment.ax, segment.ay, segment.bx, segment.by, segment.r) <= 0) return true;
  }
  return false;
}

function renderIcon({ size, scale, rounded }) {
  const pixels = Buffer.alloc(size * size * 4);
  const step = DESIGN / size;
  const samples = SSAA * SSAA;

  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) {
      let r = 0;
      let g = 0;
      let b = 0;
      let covered = 0;

      for (let sy = 0; sy < SSAA; sy += 1) {
        for (let sx = 0; sx < SSAA; sx += 1) {
          const px = (x + (sx + 0.5) / SSAA) * step;
          const py = (y + (sy + 0.5) / SSAA) * step;
          if (rounded && sdRoundRect(px, py, DESIGN / 2, CORNER_RADIUS) > 0) continue;
          const color = insideMark(px, py, scale) ? BLACK : GREEN;
          r += color[0];
          g += color[1];
          b += color[2];
          covered += 1;
        }
      }

      const index = (y * size + x) * 4;
      if (covered === 0) {
        pixels[index] = 0;
        pixels[index + 1] = 0;
        pixels[index + 2] = 0;
        pixels[index + 3] = 0;
      } else {
        pixels[index] = Math.round(r / covered);
        pixels[index + 1] = Math.round(g / covered);
        pixels[index + 2] = Math.round(b / covered);
        pixels[index + 3] = Math.round((covered / samples) * 255);
      }
    }
  }

  return pixels;
}

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(buffer) {
  let c = 0xffffffff;
  for (let i = 0; i < buffer.length; i += 1) c = CRC_TABLE[(c ^ buffer[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function chunk(type, data) {
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length, 0);
  const typed = Buffer.concat([Buffer.from(type, 'ascii'), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(typed), 0);
  return Buffer.concat([length, typed, crc]);
}

const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

function encodePng(width, height, rgba) {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header[8] = 8; // bit depth
  header[9] = 6; // color type: RGBA
  header[10] = 0;
  header[11] = 0;
  header[12] = 0;

  const stride = width * 4;
  const raw = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y += 1) {
    raw[y * (stride + 1)] = 0; // filter: none
    rgba.copy(raw, y * (stride + 1) + 1, y * stride, (y + 1) * stride);
  }

  return Buffer.concat([
    PNG_SIGNATURE,
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(raw, { level: 9 })),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

function paeth(a, b, c) {
  const p = a + b - c;
  const pa = Math.abs(p - a);
  const pb = Math.abs(p - b);
  const pc = Math.abs(p - c);
  if (pa <= pb && pa <= pc) return a;
  return pb <= pc ? b : c;
}

function decodePng(buffer) {
  if (!buffer.subarray(0, 8).equals(PNG_SIGNATURE)) throw new Error('不是 PNG 文件');

  let offset = 8;
  let width = 0;
  let height = 0;
  let bitDepth = 0;
  let colorType = 0;
  const idat = [];

  while (offset < buffer.length) {
    const length = buffer.readUInt32BE(offset);
    const type = buffer.toString('ascii', offset + 4, offset + 8);
    const data = buffer.subarray(offset + 8, offset + 8 + length);
    const crc = buffer.readUInt32BE(offset + 8 + length);
    if (crc32(Buffer.concat([Buffer.from(type, 'ascii'), data])) !== crc) {
      throw new Error(`${type} 区块 CRC 校验失败`);
    }
    if (type === 'IHDR') {
      width = data.readUInt32BE(0);
      height = data.readUInt32BE(4);
      bitDepth = data[8];
      colorType = data[9];
    } else if (type === 'IDAT') {
      idat.push(data);
    } else if (type === 'IEND') {
      break;
    }
    offset += 12 + length;
  }

  if (bitDepth !== 8 || colorType !== 6) throw new Error('仅支持 8 位 RGBA PNG');

  const stride = width * 4;
  const raw = inflateSync(Buffer.concat(idat));
  const pixels = Buffer.alloc(stride * height);

  for (let y = 0; y < height; y += 1) {
    const filter = raw[y * (stride + 1)];
    const line = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1));
    for (let i = 0; i < stride; i += 1) {
      const a = i >= 4 ? pixels[y * stride + i - 4] : 0;
      const b = y > 0 ? pixels[(y - 1) * stride + i] : 0;
      const c = i >= 4 && y > 0 ? pixels[(y - 1) * stride + i - 4] : 0;
      let value = line[i];
      if (filter === 1) value += a;
      else if (filter === 2) value += b;
      else if (filter === 3) value += Math.floor((a + b) / 2);
      else if (filter === 4) value += paeth(a, b, c);
      else if (filter !== 0) throw new Error(`未知的行过滤器 ${filter}`);
      pixels[y * stride + i] = value & 0xff;
    }
  }

  return { width, height, pixels };
}

function pixelAt(png, x, y) {
  const index = (y * png.width + x) * 4;
  return [png.pixels[index], png.pixels[index + 1], png.pixels[index + 2], png.pixels[index + 3]];
}

function summarize(png) {
  const counts = { green: 0, black: 0, transparent: 0, other: 0 };
  for (let i = 0; i < png.pixels.length; i += 4) {
    const [r, g, b, a] = [png.pixels[i], png.pixels[i + 1], png.pixels[i + 2], png.pixels[i + 3]];
    if (a === 0) counts.transparent += 1;
    else if (r === GREEN[0] && g === GREEN[1] && b === GREEN[2]) counts.green += 1;
    else if (r === BLACK[0] && g === BLACK[1] && b === BLACK[2]) counts.black += 1;
    else counts.other += 1;
  }
  return counts;
}

function verifyIcon(file, { size, rounded }) {
  const png = decodePng(readFileSync(file));
  if (png.width !== size || png.height !== size) {
    throw new Error(`${file} 尺寸错误：${png.width}×${png.height}，期望 ${size}×${size}`);
  }

  const counts = summarize(png);
  const total = size * size;
  const center = pixelAt(png, Math.floor(size / 2), Math.floor(size / 2));
  const corner = pixelAt(png, 0, 0);

  if (counts.green === 0) throw new Error(`${file} 缺少背景色像素`);
  if (counts.black / total < 0.02) throw new Error(`${file} 标记像素过少（${counts.black}）`);
  if (center[3] !== 255 || center[0] !== 0 || center[1] !== 0 || center[2] !== 0) {
    throw new Error(`${file} 中心像素应为黑色，实测 ${center.join(',')}`);
  }
  if (rounded) {
    if (corner[3] !== 0) throw new Error(`${file} 圆角外应为透明，实测 ${corner.join(',')}`);
  } else if (corner[3] !== 255 || corner[0] !== GREEN[0]) {
    throw new Error(`${file} maskable 图标应铺满背景，实测 ${corner.join(',')}`);
  }

  return { width: png.width, height: png.height, ...counts };
}

function faviconSvg() {
  const paths = [
    `<path d="M${MARK[0].ax} ${MARK[0].ay}V${MARK[0].by}" stroke-width="${MARK[0].r * 2}" />`,
    `<path d="M${MARK[1].ax} ${MARK[1].ay}L${MARK[1].bx} ${MARK[1].by}L${MARK[2].ax} ${MARK[2].ay}" stroke-width="${MARK[1].r * 2}" />`,
    `<path d="M${MARK[3].ax} ${MARK[3].ay}H${MARK[3].bx}" stroke-width="${MARK[3].r * 2}" />`,
  ].join('\n    ');

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${DESIGN} ${DESIGN}" width="${DESIGN}" height="${DESIGN}" role="img" aria-label="ClipDrop">
  <rect width="${DESIGN}" height="${DESIGN}" rx="${CORNER_RADIUS}" fill="#B9F36B" />
  <g fill="none" stroke="#000000" stroke-linecap="round" transform="translate(256 256) scale(0.88) translate(-256 -256)">
    ${paths}
  </g>
</svg>
`;
}

mkdirSync(ICON_DIR, { recursive: true });

for (const target of TARGETS) {
  const file = join(ICON_DIR, target.file);
  writeFileSync(file, encodePng(target.size, target.size, renderIcon(target)));
  const stats = verifyIcon(file, target);
  console.log(
    `ok ${target.file} ${stats.width}x${stats.height} green=${stats.green} black=${stats.black} transparent=${stats.transparent} edge=${stats.other}`,
  );
}

const svgFile = join(PUBLIC_DIR, 'favicon.svg');
writeFileSync(svgFile, faviconSvg(), 'utf8');
console.log(`ok favicon.svg ${readFileSync(svgFile, 'utf8').length} bytes`);
