// A full-screen view over the Office (the Total report) holds the 3D scenes: the town and the galaxy skip their frame
// work while held, so the view on top keeps 60 fps; the picture under it stays as it was. Counted: two holders, two releases.
let held = 0;
/** true while a view on top holds the scenes */
export const scenesHeld = () => held > 0;
/** hold (true) or release (false) the scenes */
export function holdScenes(on: boolean) { held = Math.max(0, held + (on ? 1 : -1)); }
