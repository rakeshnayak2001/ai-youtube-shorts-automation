import React from 'react';
import {AbsoluteFill, Freeze, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame,
  useVideoConfig} from 'remotion';
import {Captions} from '../Captions';
import {FilmClip, FilmProps} from '../film/FilmVideo';

// Comedy Reels: AI clips back to back (hard cuts, their own voices and sound), a hook banner, big captions.

const Clip: React.FC<{clip: FilmClip; frames: number; index: number}> = ({clip, frames, index}) => {
  const frame = useCurrentFrame();
  const {fps, width} = useVideoConfig();
  if (!clip) {
    return (
      <AbsoluteFill style={{background: '#1a1a1a', color: '#777', justifyContent: 'center', alignItems: 'center',
        fontSize: width / 16, fontFamily: 'Arial, sans-serif', fontWeight: 800}}>
        CLIP {index + 1} MISSING
      </AbsoluteFill>
    );
  }
  const playable = Math.max(1, Math.floor(clip.seconds * fps) - 1);
  const video = (
    <OffthreadVideo src={staticFile(clip.src)} volume={1}
      style={{width: '100%', height: '100%', objectFit: 'cover'}} />
  );
  return <AbsoluteFill>{frame < Math.min(playable, frames) ? video : <Freeze frame={playable - 1}>{video}</Freeze>}</AbsoluteFill>;
};

const Hook: React.FC<{text: string}> = ({text}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();
  const u = width / 1080;
  const pop = spring({frame, fps, config: {damping: 12, mass: 0.5}});
  const out = interpolate(frame, [fps * 2.6, fps * 3], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill style={{alignItems: 'center', paddingTop: height * 0.13, opacity: out}}>
      <div style={{background: 'white', color: '#111', fontFamily: "'Arial Black', Arial, sans-serif",
        fontWeight: 900, fontSize: 62 * u, lineHeight: 1.12, padding: `${16 * u}px ${30 * u}px`,
        borderRadius: 18 * u, maxWidth: width * 0.86, textAlign: 'center',
        boxShadow: `0 ${8 * u}px ${30 * u}px rgba(0,0,0,0.45)`, transform: `scale(${0.6 + 0.4 * pop})`}}>
        {text}
      </div>
    </AbsoluteFill>
  );
};

export const ComedyReel: React.FC<FilmProps> = ({script, timings, theme, film}) => {
  const {fps} = useVideoConfig();
  const clips = film?.clips ?? [];
  const hook = (script as any).hook_text as string | undefined;
  return (
    <AbsoluteFill style={{background: 'black', fontFamily: "'Arial Black', 'Montserrat', 'Helvetica Neue', Arial, sans-serif"}}>
      {timings.scenes.map((sc, i) => {
        const from = Math.round(sc.start * fps);
        const frames = Math.max(1, Math.round((sc.start + sc.duration) * fps) - from);
        return (
          <Sequence key={i} from={from} durationInFrames={frames}>
            <Clip clip={clips[i] ?? null} frames={frames} index={i} />
          </Sequence>
        );
      })}
      <Captions words={timings.words} accent={theme?.accent ?? '#FFE600'} top="64%" />
      {hook ? (
        <Sequence durationInFrames={Math.round(fps * 3)}>
          <Hook text={hook} />
        </Sequence>
      ) : null}
    </AbsoluteFill>
  );
};
