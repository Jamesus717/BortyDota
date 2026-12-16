// Just the Node built-ins tests/profiles/history.test.ts uses. The repo has no @types/node (Workers types only),
// and vitest runs on Node 22, which has node:sqlite built in.
declare module "node:fs" {
  export function readFileSync(path: string, encoding: "utf-8"): string;
}
declare module "node:sqlite" {
  interface StatementSync {
    get(...params: unknown[]): unknown;
    all(...params: unknown[]): unknown[];
    run(...params: unknown[]): { changes: number | bigint };
  }
  export class DatabaseSync {
    constructor(path: string);
    exec(sql: string): void;
    prepare(sql: string): StatementSync;
  }
}
declare module "node:module" {
  export function createRequire(from: string): (id: string) => unknown;
}
interface ImportMeta { url: string }
