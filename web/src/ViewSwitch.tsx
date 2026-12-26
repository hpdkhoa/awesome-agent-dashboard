import { isPersonal } from "./views";

// "all, personal tagged green" (dec:740): the tag on a plan, session or run that started from Personal
export const PersonalTag = ({ x }: { x: object }) => (isPersonal(x) ? <span className="personal-tag">Personal</span> : null);
