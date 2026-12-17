import { Card, Slider, Stack, Text, Title } from '@mantine/core'
import { useState } from 'react'

import { CAMERAS, type CallChoice, setPrefs, useLivePrefs } from '../../lib/live/settings'
import { sound } from '../../lib/live/sound'
import Segmented from '../Segmented'
import Toggle from '../Toggle'

/** Settings' "Watching games": the defaults the pre-game sheet starts from (kept on this device). */
export default function LivePrefsCard() {
  const prefs = useLivePrefs()
  const [volume, setVolume] = useState<number | null>(null) // while the thumb is held
  return (
    <Card withBorder padding="lg">
      <Stack gap="sm">
        <div>
          <Title order={3}>Watching games</Title>
          <Text size="sm" c="dimmed">
            How a game you watch starts. You can change all of it before kickoff and during the game.
          </Text>
        </div>
        <Segmented
          label="I call"
          variant="chips"
          options={[
            { value: 'auto', label: 'Game’s default' },
            { value: 'offense', label: 'Offense' },
            { value: 'defense', label: 'Defense' },
            { value: 'both', label: 'Both' },
            { value: 'watch', label: 'Watch' },
          ]}
          value={prefs.calls ?? 'auto'}
          onChange={(v) => setPrefs({ calls: v === 'auto' ? null : (v as CallChoice) })}
        />
        <Segmented label="Clock while I choose" grow options={[{ value: 'realtime', label: 'Real time' }, { value: 'stopped', label: 'Stopped' }]} value={prefs.clock} onChange={(clock) => setPrefs({ clock })} />
        <Toggle
          label="Delay of game"
          description="When the play clock runs out on your call, take a 5-yard penalty (off: the OC’s call is snapped)."
          checked={prefs.delayOfGame}
          onChange={(delayOfGame) => setPrefs({ delayOfGame })}
        />
        <Segmented label="Watch" grow options={[{ value: 'full', label: 'Every play' }, { value: 'highlights', label: 'Highlights' }]} value={prefs.mode} onChange={(mode) => setPrefs({ mode })} />
        <Segmented
          label="View"
          grow
          options={[
            { value: 'auto', label: 'Automatic' },
            { value: 'field', label: 'Field view' },
            { value: 'detailed', label: 'Detailed' },
          ]}
          value={prefs.view ?? 'auto'}
          onChange={(v) => setPrefs({ view: v === 'auto' ? null : (v as 'field' | 'detailed') })}
        />
        <div className="cc-prefs-field">
          <Text size="sm" fw={700}>
            Camera
          </Text>
          <Segmented label="Camera" grow options={CAMERAS} value={prefs.camera} onChange={(camera) => setPrefs({ camera })} />
          <Text size="xs" c="dimmed">
            Broadcast shows the field sideways from the sideline, like on TV: wider for passes and kicks, tighter on runs. Auto uses it when your phone is on its side.
          </Text>
        </div>
        <Toggle label="Sound" description="The crowd, the whistle and the hits. It follows your phone’s silent switch." checked={prefs.sound} onChange={(on) => setPrefs({ sound: on })} />
        {prefs.sound && (
          <div className="cc-prefs-field cc-prefs-volume">
            <Text size="sm" fw={700} id="cc-volume-label">
              Volume
            </Text>
            <Slider
              value={volume ?? prefs.volume}
              onChange={setVolume}
              onChangeEnd={(v) => {
                setVolume(null)
                setPrefs({ volume: v })
                sound.preview(true, v)
              }}
              min={0}
              max={100}
              step={5}
              size="lg"
              thumbSize={26}
              label={null}
              color="yellow"
              thumbLabel="Volume"
            />
          </div>
        )}
        <Toggle label="Vibration" description="A tap on big hits, sacks and scores (in the app)." checked={prefs.vibration} onChange={(vibration) => setPrefs({ vibration })} />
      </Stack>
    </Card>
  )
}
