import { buildPixelSpriteSheet, PIXEL_SPRITE_HEIGHT, PIXEL_SPRITE_WIDTH } from "../pixel-sprite";
import { resolveAgentAppearance } from "../agent-appearance";

const TEST_PALETTE = {
  accent: 0xf2c14e,
  hair: 0x302923,
  skin: 0xf2bd91,
  torso: 0xc95f4b,
  trousers: 0x27364a,
};

function pixelAt(frame: Uint8Array, columnFromLeft: number, rowFromTop: number) {
  const row = PIXEL_SPRITE_HEIGHT - 1 - rowFromTop;
  const offset = (row * PIXEL_SPRITE_WIDTH + columnFromLeft) * 4;
  return [frame[offset], frame[offset + 1], frame[offset + 2], frame[offset + 3]];
}

describe("pixel sprite sheet", () => {
  it("rasterizes idle and four walk frames at the expected size", () => {
    const sheet = buildPixelSpriteSheet(TEST_PALETTE);

    expect(sheet.width).toBe(PIXEL_SPRITE_WIDTH);
    expect(sheet.height).toBe(PIXEL_SPRITE_HEIGHT);
    expect(sheet.idle).toHaveLength(PIXEL_SPRITE_WIDTH * PIXEL_SPRITE_HEIGHT * 4);
    expect(sheet.walk).toHaveLength(4);
    for (const frame of sheet.walk) {
      expect(frame).toHaveLength(PIXEL_SPRITE_WIDTH * PIXEL_SPRITE_HEIGHT * 4);
    }
  });

  it("paints the palette colors into hair, torso and trousers", () => {
    const sheet = buildPixelSpriteSheet(TEST_PALETTE);

    expect(pixelAt(sheet.idle, 6, 2)).toEqual([0x30, 0x29, 0x23, 255]);
    expect(pixelAt(sheet.idle, 8, 9)).toEqual([0xc9, 0x5f, 0x4b, 255]);
    expect(pixelAt(sheet.idle, 5, 16)).toEqual([0x27, 0x36, 0x4a, 255]);
    expect(pixelAt(sheet.idle, 6, 5)[3]).toBe(255);
    expect(pixelAt(sheet.idle, 0, 0)).toEqual([0, 0, 0, 0]);
  });

  it("alternates stride frames and keeps the passing pose equal to idle", () => {
    const sheet = buildPixelSpriteSheet(TEST_PALETTE);

    expect(sheet.walk[1]).toBe(sheet.idle);
    expect(sheet.walk[3]).toBe(sheet.idle);
    expect(Buffer.from(sheet.walk[0]).equals(Buffer.from(sheet.walk[2]))).toBe(false);
    expect(Buffer.from(sheet.walk[0]).equals(Buffer.from(sheet.idle))).toBe(false);
  });

  it("mirrors the second stride frame", () => {
    const sheet = buildPixelSpriteSheet(TEST_PALETTE);
    const left = sheet.walk[0];
    const right = sheet.walk[2];

    for (let row = 0; row < PIXEL_SPRITE_HEIGHT; row += 1) {
      for (let column = 0; column < PIXEL_SPRITE_WIDTH; column += 1) {
        expect(pixelAt(right, column, row)).toEqual(
          pixelAt(left, PIXEL_SPRITE_WIDTH - 1 - column, row),
        );
      }
    }
  });

  it("produces distinct sheets for distinct agent appearances", () => {
    const first = buildPixelSpriteSheet(resolveAgentAppearance("agent-a"));
    const second = buildPixelSpriteSheet(resolveAgentAppearance("agent-b"));
    const same = buildPixelSpriteSheet(resolveAgentAppearance("agent-a"));

    expect(Buffer.from(first.idle).equals(Buffer.from(same.idle))).toBe(true);
    expect(Buffer.from(first.idle).equals(Buffer.from(second.idle))).toBe(false);
  });
});
