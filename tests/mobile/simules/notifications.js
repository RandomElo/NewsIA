import { vi } from "vitest";
export const AndroidImportance = { LOW: 2 };
export const setNotificationHandler = vi.fn();
export const setNotificationChannelAsync = vi.fn(async () => {});
export const scheduleNotificationAsync = vi.fn(async () => {});
export const dismissNotificationAsync = vi.fn(async () => {});
export const cancelScheduledNotificationAsync = vi.fn(async () => {});
export const requestPermissionsAsync = vi.fn(async () => ({ granted: true }));
