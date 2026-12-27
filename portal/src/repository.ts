/** Where the code, the guides and the reports are. */
export const repository =
  "https://github.com/tejas-ae/IDP-Internal-Developer-Platform";
/**
 * Everybody can open the repository since December 26, 2026. Should it ever become private again, set this to
 * false. Others would only find "404" there, so the pages that anybody can open then stop leading to it.
 */
export const isPublic: boolean = true;
/** The repository for people who can open it: the team behind the sign-in, or everybody once it is public. */
export const sourceFor = (team: boolean) =>
  team || isPublic ? repository : null;
export const guide = (path: string) => `${repository}/blob/main/${path}`;
