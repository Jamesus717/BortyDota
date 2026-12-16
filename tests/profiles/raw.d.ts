// Vite's ?raw imports (the golden .build files in guide.test.ts) are plain strings.
declare module "*?raw" {
  const text: string;
  export default text;
}
