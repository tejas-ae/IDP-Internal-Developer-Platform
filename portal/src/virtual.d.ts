/** The guides in docs/, one at a time. The build reads them, see vite.config.ts. */
declare module "virtual:guides" {
  export const guides: Record<string, () => Promise<{ default: string }>>;
}
