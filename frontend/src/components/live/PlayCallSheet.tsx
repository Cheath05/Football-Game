import { Drawer, Modal } from '@mantine/core'

import type { LiveClientMessage, LiveDecision } from '../../api/types'
import { useDevice } from '../../lib/device'
import { sheetTitle } from '../../lib/live/calls'
import PlayPicker, { type SheetClock } from './PlayPicker'

/** The calls the user owes for the coming snap (``decision.need``), in the Detailed view: the
 * picture cards of PlayPicker, in a sheet from the bottom on a phone and a dialog on a computer. */
export default function PlayCallSheet({ decision, liveId, offenseBook, onAnswer, clock, onReplay }: {
  decision: LiveDecision | null
  liveId: string
  offenseBook: string | null
  onAnswer: (calls: LiveClientMessage[]) => void
  clock?: SheetClock
  onReplay?: () => void // see the last play again first (the sheet comes back after it)
}) {
  const { phone } = useDevice()
  const name = decision ? sheetTitle(decision) : ''
  const title = onReplay ? (
    <span className="cc-sheet-title-row">
      <span>{name}</span>
      <button type="button" className="cc-sheet-replay" onClick={onReplay}>
        <span aria-hidden="true">↺</span> Replay
      </button>
    </span>
  ) : (
    name
  )
  const body = decision ? <PlayPicker key={decision.snap} decision={decision} liveId={liveId} offenseBook={offenseBook} onAnswer={onAnswer} clock={clock} /> : null
  if (phone) {
    return (
      <Drawer
        opened={decision !== null}
        onClose={() => onAnswer([])}
        position="bottom"
        size="auto"
        title={title}
        radius="lg"
        closeButtonProps={{ 'aria-label': 'Let the AI call it' }}
        classNames={{ content: 'cc-sheet', header: 'cc-sheet-head', title: 'cc-sheet-title', body: 'cc-sheet-body' }}
      >
        {body}
      </Drawer>
    )
  }
  return (
    <Modal opened={decision !== null} onClose={() => onAnswer([])} title={title} size="lg" closeButtonProps={{ 'aria-label': 'Let the AI call it' }}>
      {body}
    </Modal>
  )
}
