import { mix, rgb, shade, SKINS, WHITE, lightness, type Kit } from '../pixel/palette'
import { M, MATERIALS } from './skeleton'
import type { Ramp, Ramps } from './raster'

// A kit's colours as the painter wants them (raster.ts): four tones for each material, worked out from
// the team's uniform (palette.ts) and the player's skin.

const num = (hex: string): number => {
  const [r, g, b] = rgb(hex)
  return (r << 16) | (g << 8) | b
}

/** A colour in four tones: dark, shade, itself, light. Darks lean blue and lights warm, as under a
 * stadium's lights; a colour that's nearly black gets lighter tones, so its shape still reads. */
export function ramp(c: string, gloss = 0.22): Ramp {
  const l = lightness(c)
  if (l < 0.13) return [num(mix(c, '#05070c', 0.5)), num(c), num(mix(c, '#5a6478', 0.24)), num(mix(c, '#9aa6bd', 0.42))]
  const dark = mix(c, '#0a0d1e', l > 0.8 ? 0.42 : 0.52)
  const low = mix(c, '#141a33', l > 0.8 ? 0.2 : 0.27)
  return [num(dark), num(low), num(c), num(mix(c, '#fff8e6', l > 0.8 ? 0.6 : gloss))]
}

export function ramps(kit: Kit, skin: number): Ramps {
  const [s, sd] = SKINS[Math.max(0, Math.min(SKINS.length - 1, skin))]
  const out: Ramp[] = Array.from({ length: MATERIALS }, () => [0, 0, 0, 0] as const)
  out[M.jersey] = ramp(kit.jersey)
  out[M.number] = ramp(kit.trim, 0)
  out[M.trim] = ramp(kit.trim)
  out[M.pants] = ramp(kit.pants)
  out[M.seam] = ramp(kit.pants === kit.jersey ? kit.trim : kit.jersey === WHITE ? kit.trim : kit.jersey)
  out[M.skin] = [num(mix(sd, '#1a0f14', 0.4)), num(sd), num(s), num(mix(s, '#fff0dc', 0.28))]
  out[M.glove] = ramp(kit.trim === WHITE || lightness(kit.trim) > 0.5 ? '#e9e9ec' : kit.trim)
  out[M.sock] = ramp(kit.socks)
  out[M.shoe] = ramp(lightness(kit.socks) > 0.7 ? '#24262e' : '#e6e7ea')
  out[M.helmet] = ramp(kit.helmet, 0.3)
  out[M.stripe] = ramp(kit.stripe, 0.4)
  out[M.mask] = ramp(kit.mask, 0.3)
  out[M.ball] = [num('#3d1c0c'), num('#5f2d13'), num('#8a4720'), num('#b0673a')]
  out[M.lace] = ramp('#f3ece0', 0)
  out[M.visor] = [num('#08090d'), num('#12141b'), num('#1b1e28'), num('#3a4152')]
  return out
}

export { shade }
