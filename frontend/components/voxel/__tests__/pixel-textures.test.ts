import { buildPixelBandData, buildPixelSpeckleData } from "../pixel-textures";

function luminanceAt(data: Uint8Array, size: number, column: number, row: number) {
  return data[(row * size + column) * 4];
}

describe("pixel texture generators", () => {
  it("builds a square speckle texture with mostly-white multiply values", () => {
    const size = 32;
    const { data, size: textureSize } = buildPixelSpeckleData(size);

    expect(textureSize).toBe(size);
    expect(data).toHaveLength(size * size * 4);
    let darker = 0;
    for (let index = 0; index < size * size; index += 1) {
      const value = data[index * 4];
      expect(data[index * 4 + 3]).toBe(255);
      expect(value).toBeGreaterThanOrEqual(200);
      if (value < 245) darker += 1;
    }
    expect(darker).toBeGreaterThan(0);
    expect(darker).toBeLessThan(size * size * 0.3);
  });

  it("is deterministic for the same size", () => {
    expect(
      Buffer.from(buildPixelSpeckleData(16).data)
        .equals(Buffer.from(buildPixelSpeckleData(16).data)),
    ).toBe(true);
  });

  it("alternates band brightness along texture rows", () => {
    const size = 16;
    const bandHeight = 4;
    const { data, size: textureSize } = buildPixelBandData(size, bandHeight);

    expect(textureSize).toBe(size);
    const firstBand = luminanceAt(data, size, 8, 1);
    const secondBand = luminanceAt(data, size, 8, bandHeight + 1);
    expect(firstBand).toBeGreaterThan(secondBand);
    // 行内保持一致（除了错缝），整体行数与尺寸一致
    expect(data).toHaveLength(size * size * 4);
  });
});
