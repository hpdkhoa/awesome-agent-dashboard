// Ctrl+Enter in a message box sends the message (the owner's words, 2026-12-08: "I need the hotkey Ctrl + enter to
// send directly the message"). Cmd+Enter on a Mac. A plain Enter stays a new line; a key press that is part of typing
// a Vietnamese or other composed letter never sends.
type Key = { key: string; ctrlKey: boolean; metaKey: boolean; nativeEvent?: { isComposing?: boolean }; preventDefault: () => void };

export const isSendKey = (e: Key) => e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.nativeEvent?.isComposing;

export const onSendKey = (send: () => void, off = false) => (e: Key) => {
  if (!isSendKey(e)) return;
  e.preventDefault();
  if (!off) send();
};

export const SEND_KEY_HINT = "Ctrl+Enter sends";
