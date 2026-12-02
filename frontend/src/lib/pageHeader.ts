import { createContext, useContext, useEffect } from 'react'

// What the page on screen calls itself, and where Back goes when there's no history to go back
// through (a page opened from a link or a reload). The browse shell's header shows the title and
// the browser's tab says it ("Georgia · CFB Coach"). A page sets both with usePageHeader; the
// shell that shows them provides the context.

const GAME = 'CFB Coach'

export interface PageHeader {
  title: string | null // null: the shell names the kind of page
  parent: string | null // an address in the game ("/teams/georgia")
}

export interface PageHeaderState extends PageHeader {
  set: (header: PageHeader) => void
  inShell: boolean // the browse shell shows the title in its header (the career's frame doesn't)
}

export const PageHeaderContext = createContext<PageHeaderState>({ title: null, parent: null, set: () => undefined, inShell: false })

/** Whether the page is in the browse shell, whose header already says what the page is. */
export function useInBrowseShell(): boolean {
  return useContext(PageHeaderContext).inShell
}

/** The header the page on screen has given itself. */
export function usePageHeaderValue(): PageHeader {
  const { title, parent } = useContext(PageHeaderContext)
  return { title, parent }
}

/** Name the page on screen, and say what it belongs to, while it is shown. */
export function usePageHeader(title: string | null, parent: string | null = null) {
  const { set } = useContext(PageHeaderContext)
  useEffect(() => {
    set({ title, parent })
    document.title = title ? `${title} · ${GAME}` : GAME
    return () => {
      set({ title: null, parent: null })
      document.title = GAME
    }
  }, [title, parent, set])
}
