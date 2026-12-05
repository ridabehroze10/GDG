import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import { Composition } from "remotion";
import { Demo } from "./Demo";
import { FPS, H, TOTAL, W } from "./theme";

export const Root = () => (
  <Composition id="TokenEquityDemo" component={Demo} durationInFrames={TOTAL} fps={FPS} width={W} height={H} />
);
