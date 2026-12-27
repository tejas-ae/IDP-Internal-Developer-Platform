/** Where the code, the guides and the reports are. */
export const repository =
  "https://github.com/tejas-ae/IDP-Internal-Developer-Platform";
/**
 * As long as the repository is private, everybody else only finds "404" there. So the pages that anybody can
 * open do not lead to it. Set this to true on the day it becomes public.
 */
export const isPublic: boolean = false;
/** The repository for people who can open it: the team behind the sign-in, or everybody once it is public. */
export const sourceFor = (team: boolean) =>
  team || isPublic ? repository : null;
export const guide = (path: string) => `${repository}/blob/main/${path}`;
