/**
 * 程序化像素纹理：为平色体素块补充像素颗粒感。
 * 输出为乘法贴图（越白越不改变底色），由调用方包成 THREE.DataTexture。
 */

export type PixelTextureData = {
  data: Uint8Array;
  size: number;
};

/**
 * 草地噪点：底为纯白（不改变颜色），稀疏撒布稍暗/稍亮的颗粒，
 * 低分辨率渲染下读作草地/土地的斑驳感。
 */
export function buildPixelSpeckleData(size = 32, density = 0.14): PixelTextureData {
  const data = new Uint8Array(size * size * 4);
  for (let row = 0; row < size; row += 1) {
    for (let column = 0; column < size; column += 1) {
      const offset = (row * size + column) * 4;
      const noise = hash2(column, row);
      let value = 255;
      if (noise < density * 0.55) value = 226;
      else if (noise < density) value = 238;
      else if (noise > 1 - density * 0.35) value = 255;
      else value = 248;
      data[offset] = value;
      data[offset + 1] = value;
      data[offset + 2] = value;
      data[offset + 3] = 255;
    }
  }
  return { data, size };
}

/**
 * 屋面横纹：沿高度交替明暗的行（DataTexture 第 0 行是贴图底部），
 * 在 cone 屋顶上读作瓦片分层，同时为屋顶提供双色明度差。
 */
export function buildPixelBandData(size = 16, bandHeight = 4): PixelTextureData {
  const data = new Uint8Array(size * size * 4);
  for (let row = 0; row < size; row += 1) {
    const bandIndex = Math.floor(row / bandHeight);
    const isShadowBand = bandIndex % 2 === 1;
    const isEaveRow = row % bandHeight === 0;
    for (let column = 0; column < size; column += 1) {
      const offset = (row * size + column) * 4;
      let value = isShadowBand ? 210 : 255;
      if (isEaveRow) value = Math.min(value, 228);
      // 瓦片错缝：奇数带横向错开 1px 的暗缝
      if (isShadowBand && (column + bandIndex) % 2 === 0) value = Math.max(190, value - 16);
      data[offset] = value;
      data[offset + 1] = value;
      data[offset + 2] = value;
      data[offset + 3] = 255;
    }
  }
  return { data, size };
}

/**
 * 径向渐隐纹理：RGB 为白色，alpha 从中心向边缘平方衰减。
 * 配合 meshBasicMaterial 的 color 用作接触阴影（深色）或灯光光晕（暖色）。
 */
export function buildRadialShadowData(size = 32): PixelTextureData {
  const data = new Uint8Array(size * size * 4);
  const half = size / 2;
  for (let row = 0; row < size; row += 1) {
    for (let column = 0; column < size; column += 1) {
      const offset = (row * size + column) * 4;
      const dx = (column + 0.5 - half) / half;
      const dz = (row + 0.5 - half) / half;
      const distance = Math.min(1, Math.hypot(dx, dz));
      const falloff = 1 - distance * distance;
      const alpha = Math.round(Math.max(0, falloff) ** 1.6 * 96);
      data[offset] = 255;
      data[offset + 1] = 255;
      data[offset + 2] = 255;
      data[offset + 3] = alpha;
    }
  }
  return { data, size };
}

/** 确定性散列噪声（无随机数，保证快照可复现）。 */
function hash2(x: number, y: number): number {
  let hash = (x * 374761393 + y * 668265263) >>> 0;
  hash = Math.imul(hash ^ (hash >>> 13), 1274126177) >>> 0;
  return ((hash ^ (hash >>> 16)) >>> 0) / 4294967295;
}
