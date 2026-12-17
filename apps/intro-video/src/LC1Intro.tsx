import { AbsoluteFill, Audio, Sequence, staticFile } from "remotion";
import { COLORS, SCENES } from "./timing";
import { ColdOpen, Hook, FiveScenarios } from "./scenes/Intro";
import {
  Feature3D,
  FeatureAirspace,
  FeatureNavigation,
  FeatureShelter,
  FeatureFHIR,
} from "./scenes/Features";
import { Numbers, ComingNext, CTA } from "./scenes/Outro";

export const LC1Intro: React.FC = () => {
  return (
    <AbsoluteFill style={{ backgroundColor: COLORS.white, fontFamily: "'Segoe UI', 'Helvetica Neue', sans-serif" }}>
      <Audio src={staticFile("audio/narration.mp3")} volume={1} />

      <Sequence from={SCENES.coldOpen.start} durationInFrames={SCENES.coldOpen.duration}>
        <ColdOpen />
      </Sequence>

      <Sequence from={SCENES.hook.start} durationInFrames={SCENES.hook.duration}>
        <Hook />
      </Sequence>

      <Sequence from={SCENES.fiveScenarios.start} durationInFrames={SCENES.fiveScenarios.duration}>
        <FiveScenarios />
      </Sequence>

      <Sequence from={SCENES.feature3D.start} durationInFrames={SCENES.feature3D.duration}>
        <Feature3D />
      </Sequence>

      <Sequence from={SCENES.featureAirspace.start} durationInFrames={SCENES.featureAirspace.duration}>
        <FeatureAirspace />
      </Sequence>

      <Sequence from={SCENES.featureNavigation.start} durationInFrames={SCENES.featureNavigation.duration}>
        <FeatureNavigation />
      </Sequence>

      <Sequence from={SCENES.featureShelter.start} durationInFrames={SCENES.featureShelter.duration}>
        <FeatureShelter />
      </Sequence>

      <Sequence from={SCENES.featureFHIR.start} durationInFrames={SCENES.featureFHIR.duration}>
        <FeatureFHIR />
      </Sequence>

      <Sequence from={SCENES.numbers.start} durationInFrames={SCENES.numbers.duration}>
        <Numbers />
      </Sequence>

      <Sequence from={SCENES.comingNext.start} durationInFrames={SCENES.comingNext.duration}>
        <ComingNext />
      </Sequence>

      <Sequence from={SCENES.cta.start} durationInFrames={SCENES.cta.duration}>
        <CTA />
      </Sequence>
    </AbsoluteFill>
  );
};
