import "@testing-library/jest-dom";

globalThis.fetch = async () => {
  throw new Error("External fetch disabled in unit tests. Mock the API response.");
};

beforeEach(() => {
  let seed = 42;
  jest.spyOn(Math, "random").mockImplementation(() => {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  });
});

class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

if (typeof window !== "undefined" && !window.ResizeObserver) {
  window.ResizeObserver = ResizeObserverMock as typeof ResizeObserver;
}
