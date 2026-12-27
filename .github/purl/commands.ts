// Claude Code runs some lines of a skill as commands, by itself, when it loads the skill. This file is
// copied to the watched repo beside merge.ts, so it needs nothing.

/**
 * Each one from its mark to its end, over as many lines as it takes. This finds more than Claude Code
 * runs, because a mark that only looks like one costs a person a glance.
 */
export const commands = (text: string): string[] =>
  text.match(/!`[^`]*`?|(?:`{3}|~{3})[^\S\n]*!(?:(?!`{3}|~{3})[\s\S])*(?:`{3}|~{3})?/g) ?? [];
