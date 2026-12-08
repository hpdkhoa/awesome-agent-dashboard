import { expect, test, vi } from "vitest";
import { onSendKey } from "../web/src/sendKey";

const key = (over: object) => ({ key: "Enter", ctrlKey: false, metaKey: false, preventDefault: vi.fn(), ...over });

test("Ctrl+Enter and Cmd+Enter send; a plain Enter, a composing key and a busy box do not", () => {
  const send = vi.fn();
  const ctrl = key({ ctrlKey: true });
  onSendKey(send)(ctrl);
  onSendKey(send)(key({ metaKey: true }));
  expect(send).toHaveBeenCalledTimes(2);
  expect(ctrl.preventDefault).toHaveBeenCalled();
  const plain = key({});
  onSendKey(send)(plain);
  onSendKey(send)(key({ ctrlKey: true, key: "a" }));
  onSendKey(send)(key({ ctrlKey: true, nativeEvent: { isComposing: true } }));
  onSendKey(send, true)(key({ ctrlKey: true }));
  expect(send).toHaveBeenCalledTimes(2);
  expect(plain.preventDefault).not.toHaveBeenCalled(); // a plain Enter stays a new line
});
