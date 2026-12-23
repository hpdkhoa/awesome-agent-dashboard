// The lint check (the owner, 2026-12-23: "do A + B + C and push"; A: the lint check and the hook-rule breaks).
// Errors stop the check (npm run lint, and CI): a React hook called in a loop, a callback or after an early return, and
// a dialog or menu drawn outside web/src/Popup.tsx. Warnings are listed and do not stop it: effect dependencies and the
// accessibility hints.
import tseslint from "typescript-eslint";
import hooks from "eslint-plugin-react-hooks";
import a11y from "eslint-plugin-jsx-a11y";

// the plugin's recommended rules, each as a warning; a rule it keeps off stays off
const off = (v) => v === "off" || v === 0 || (Array.isArray(v) && (v[0] === "off" || v[0] === 0));
const warn = (rules) => Object.fromEntries(Object.entries(rules).filter(([, v]) => !off(v)).map(([k, v]) => [k, Array.isArray(v) ? ["warn", ...v.slice(1)] : "warn"]));
const onePopup = {
  selector: "JSXOpeningElement[name.name=/^[a-z]/] > JSXAttribute[name.name='role'][value.value=/^(dialog|menu|alertdialog)$/]",
  message: "Draw a dialog or a menu with <Popup> (web/src/Popup.tsx), so focus, Escape and closing behave the same in every popup.",
};
const nativeDialog = { selector: "JSXOpeningElement[name.name='dialog']", message: "Use <ModalPopup> (web/src/Popup.tsx) for a native dialog." };

export default [
  { ignores: ["web/src/office3d/engine/**"] },
  {
    files: ["web/src/**/*.ts", "web/src/**/*.tsx"],
    languageOptions: { parser: tseslint.parser, parserOptions: { ecmaFeatures: { jsx: true } } },
    linterOptions: { reportUnusedDisableDirectives: "off" },
    plugins: { "react-hooks": hooks, "jsx-a11y": a11y },
    rules: {
      ...warn(a11y.flatConfigs.recommended.rules),
      "react-hooks/rules-of-hooks": "error",
      "react-hooks/exhaustive-deps": "warn",
      "no-restricted-syntax": ["error", onePopup, nativeDialog],
    },
  },
  // the one place that draws popups
  { files: ["web/src/Popup.tsx"], rules: { "no-restricted-syntax": "off" } },
];
