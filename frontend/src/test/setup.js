import '@testing-library/jest-dom';
import { vi } from 'vitest';

const localStorageMock = {
  getItem: vi.fn(),
  setItem: vi.fn(),
  removeItem: vi.fn(),
  clear: vi.fn(),
};

Object.defineProperty(window, 'localStorage', {
  value: localStorageMock,
});

// Classes (não arrow functions): o código chama `new ResizeObserver(...)`,
// e no vitest 5 um vi.fn com implementação em arrow function não é construtor.
class ObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
global.ResizeObserver = ObserverStub;
global.IntersectionObserver = ObserverStub;
