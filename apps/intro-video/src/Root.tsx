import { Composition } from "remotion";
import { LC1Intro } from "./LC1Intro";
import { FPS, WIDTH, HEIGHT, TOTAL_FRAMES } from "./timing";

export const Root: React.FC = () => {
  return (
    <>
      <Composition
        id="LC1Intro"
        component={LC1Intro}
        durationInFrames={TOTAL_FRAMES}
        fps={FPS}
        width={WIDTH}
        height={HEIGHT}
      />
    </>
  );
};
