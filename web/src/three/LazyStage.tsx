import { lazy, Suspense, type ComponentProps } from "react";

// The 3D engine is most of the bundle, so it loads after the page's text and numbers.
const ItemStage = lazy(() => import("./ItemStage").then((m) => ({ default: m.ItemStage })));

export function LazyStage(props: ComponentProps<typeof ItemStage>) {
  return (
    <Suspense fallback={props.fallback}>
      <ItemStage {...props} />
    </Suspense>
  );
}
