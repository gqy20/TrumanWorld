/**
 * 程序化像素精灵：把居民渲染为手工排布的 16×22 像素小人（正面视角），
 * 调色板来自 resolveAgentAppearance，每位居民颜色稳定可复现。
 *
 * 帧结构：idle 一帧 + walk 四帧（跨步-并拢-跨步镜像-并拢）。
 * 图例：`.` 透明，`h` 发，`s` 肤，`e` 眼，`t` 衣，`a` 饰，`p` 裤，`x` 鞋。
 */

export const PIXEL_SPRITE_WIDTH = 16;
export const PIXEL_SPRITE_HEIGHT = 22;

/** 与 agent-motion 的步幅周期（0.52 单位）对齐：每 0.26 单位换一帧。 */
export const PIXEL_SPRITE_WALK_FRAME_DISTANCE = 0.26;

export type PixelSpritePalette = {
  accent: number;
  hair: number;
  skin: number;
  torso: number;
  trousers: number;
};

export type PixelSpriteSheet = {
  height: number;
  idle: Uint8Array;
  walk: Uint8Array[];
  width: number;
};

const IDLE_ROWS = [
  "................",
  ".....hhhhhh.....",
  "....hhhhhhhh....",
  "....hhhhhhhh....",
  "....hssssssh....",
  "....hsessesh....",
  "....ssssssss....",
  ".....ssssss.....",
  "....tttttttt....",
  "...tttttttttt...",
  "...tttaaaattt...",
  "..stttttttttts..",
  "..stttttttttts..",
  "...tttttttttt...",
  "....pppppppp....",
  "....ppp..ppp....",
  "....ppp..ppp....",
  "....ppp..ppp....",
  "....ppp..ppp....",
  "....ppp..ppp....",
  "....xxx..xxx....",
  "....xxx..xxx....",
] as const;

/** 跨步帧：承重腿伸直，摆动腿收短离地，左右镜像得到反向跨步。 */
const WALK_A_ROWS = [
  "................",
  ".....hhhhhh.....",
  "....hhhhhhhh....",
  "....hhhhhhhh....",
  "....hssssssh....",
  "....hsessesh....",
  "....ssssssss....",
  ".....ssssss.....",
  "....tttttttt....",
  "...tttttttttt...",
  "...tttaaaattt...",
  "..stttttttttts..",
  "...stttttttts...",
  "....tttttttt....",
  "....pppppppp....",
  "...ppp...ppp....",
  "...ppp...ppp....",
  "...ppp....pp....",
  "...ppp....p.....",
  "...ppp....p.....",
  "...xxx....x.....",
  "...xxx....x.....",
] as const;

type LegendKey = "a" | "e" | "h" | "p" | "s" | "t" | "x";

const LEGEND: Record<LegendKey, string> = {
  a: "accent",
  e: "eye",
  h: "hair",
  p: "trousers",
  s: "skin",
  t: "torso",
  x: "shoe",
};

export function buildPixelSpriteSheet(palette: PixelSpritePalette): PixelSpriteSheet {
  const colors = resolveColors(palette);
  const idle = rasterize(IDLE_ROWS, colors);
  const stride = rasterize(WALK_A_ROWS, colors);
  const strideMirrored = rasterize(mirrorRows(WALK_A_ROWS), colors);
  return {
    height: PIXEL_SPRITE_HEIGHT,
    idle,
    walk: [stride, idle, strideMirrored, idle],
    width: PIXEL_SPRITE_WIDTH,
  };
}

function resolveColors(palette: PixelSpritePalette): Record<string, [number, number, number]> {
  return {
    accent: toRgb(palette.accent),
    eye: [43, 35, 32],
    hair: toRgb(palette.hair),
    shoe: scaleRgb(toRgb(palette.trousers), 0.55),
    skin: toRgb(palette.skin),
    torso: toRgb(palette.torso),
    trousers: toRgb(palette.trousers),
  };
}

function rasterize(
  rows: readonly string[],
  colors: Record<string, [number, number, number]>,
): Uint8Array {
  if (rows.length !== PIXEL_SPRITE_HEIGHT) {
    throw new Error(`Sprite expects ${PIXEL_SPRITE_HEIGHT} rows, got ${rows.length}`);
  }
  const data = new Uint8Array(PIXEL_SPRITE_WIDTH * PIXEL_SPRITE_HEIGHT * 4);
  rows.forEach((row, rowIndex) => {
    if (row.length !== PIXEL_SPRITE_WIDTH) {
      throw new Error(`Sprite row ${rowIndex} expects ${PIXEL_SPRITE_WIDTH} px, got ${row.length}`);
    }
    // DataTexture 的第一行对应贴图底部，写入时翻转行序
    const targetRow = PIXEL_SPRITE_HEIGHT - 1 - rowIndex;
    for (let column = 0; column < row.length; column += 1) {
      const offset = (targetRow * PIXEL_SPRITE_WIDTH + column) * 4;
      const key = row[column];
      if (key === ".") continue;
      const colorName = LEGEND[key as LegendKey];
      const color = colorName ? colors[colorName] : undefined;
      if (!color) throw new Error(`Unknown sprite pixel "${key}" at row ${rowIndex}`);
      data[offset] = color[0];
      data[offset + 1] = color[1];
      data[offset + 2] = color[2];
      data[offset + 3] = 255;
    }
  });
  return data;
}

function mirrorRows(rows: readonly string[]): string[] {
  return rows.map((row) => row.split("").reverse().join(""));
}

function toRgb(hex: number): [number, number, number] {
  return [(hex >> 16) & 0xff, (hex >> 8) & 0xff, hex & 0xff];
}

function scaleRgb(rgb: [number, number, number], factor: number): [number, number, number] {
  return [
    Math.round(rgb[0] * factor),
    Math.round(rgb[1] * factor),
    Math.round(rgb[2] * factor),
  ];
}
