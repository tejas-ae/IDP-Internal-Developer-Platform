/** The few parts of Node that tests use to look into the repository. Pages never run there. */
declare module "node:fs" {
  export function existsSync(path: string): boolean;
  export function readdirSync(path: string): string[];
}
