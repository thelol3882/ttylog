import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export type QueryParams<
  Path extends keyof paths,
  Method extends keyof paths[Path],
> = paths[Path][Method] extends { parameters: { query?: infer Q } } ? Q : never;
