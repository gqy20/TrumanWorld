import { parseMentalState } from "@/lib/agent-utils";

describe("parseMentalState", () => {
  it("parses emotions and last change from agent status", () => {
    const mental = parseMentalState({
      mental_state: {
        emotions: { joy: 0.6, sadness: 0.1, fear: 0.2, anger: 0.0, arousal: 0.55 },
        last_change: { tick: 3, reason: "talk" },
      },
    });

    expect(mental).not.toBeNull();
    expect(mental?.emotions).toEqual({
      joy: 0.6,
      sadness: 0.1,
      fear: 0.2,
      anger: 0,
      arousal: 0.55,
    });
    expect(mental?.lastChange).toEqual({ tick: 3, reason: "talk" });
  });

  it("returns null when status lacks mental_state", () => {
    expect(parseMentalState({ energy: 0.8 })).toBeNull();
    expect(parseMentalState(undefined)).toBeNull();
    expect(parseMentalState(null)).toBeNull();
  });

  it("clamps out-of-range values and drops reasonless last change", () => {
    const mental = parseMentalState({
      mental_state: {
        emotions: { joy: 1.7, sadness: -0.4, fear: "bad", anger: 0, arousal: 0.3 },
        last_change: { tick: 9 },
      },
    });

    expect(mental?.emotions.joy).toBe(1);
    expect(mental?.emotions.sadness).toBe(0);
    expect(mental?.emotions.fear).toBe(0);
    expect(mental?.lastChange).toBeNull();
  });

  it("returns null for malformed mental_state shapes", () => {
    expect(parseMentalState({ mental_state: "corrupted" })).toBeNull();
    expect(parseMentalState({ mental_state: { emotions: "corrupted" } })).toBeNull();
  });
});
