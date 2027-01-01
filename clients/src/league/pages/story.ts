/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in story.json. */
import { STORY_CSS } from "../story.styles";

export const css = STORY_CSS;
export const load = () => import("../StoryTab").then((code) => code.storyTab);
