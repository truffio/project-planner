// Where the plan format guide lives. The guide is `docs/format/guide.md` in the project repository;
// until the service serves a local copy, the repository page is what the link opens.
export const FORMAT_GUIDE_URL = 'https://github.com/truffio/project-planner/blob/main/docs/format/guide.md'

/** Open the guide in a new tab (the Help menu entry and the empty-folder link). */
export function openFormatGuide(): void {
  window.open(FORMAT_GUIDE_URL, '_blank', 'noopener,noreferrer')
}
