import { Button } from '@mantine/core'
import { useNavigate, useRouter } from '@tanstack/react-router'

import { useInBrowseShell } from '../lib/pageHeader'

/** Back, for the world's pages inside a career's frame (the browse shell has its own in its bar):
 * through the history, or to ``parent`` when there is none (a page opened from a link). */
export default function PageBack({ parent }: { parent: string }) {
  const inShell = useInBrowseShell()
  const router = useRouter()
  const navigate = useNavigate()
  if (inShell) return null
  const back = () => (router.history.canGoBack() ? router.history.back() : void navigate({ href: parent }))
  return (
    <Button variant="subtle" color="gray" size="compact-md" onClick={back} style={{ alignSelf: 'flex-start' }} leftSection={<span aria-hidden="true">‹</span>}>
      Back
    </Button>
  )
}
