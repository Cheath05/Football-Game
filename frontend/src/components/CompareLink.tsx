import { Button } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useCareer } from '../api/hooks'

/** "Compare": opens the compare view with this person on the first side (p<id> a player, r<id> a
 * recruit), to pick the second there. Only in a career (comparing needs one). */
export default function CompareLink({ person, name, variant = 'light' }: { person: string; name: string; variant?: 'light' | 'subtle' | 'default' }) {
  const career = useCareer()
  if (!career.data) return null
  return (
    <Button renderRoot={(props) => <Link to="/compare" search={{ a: person }} {...props} />} variant={variant} size="md" className="cc-compare-link" aria-label={`Compare ${name} with someone`}>
      Compare
    </Button>
  )
}
