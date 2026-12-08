// Adapted from footsim frontend/src/components/Layout.tsx @124b08b
import { AppShell, Badge, Button, Center, Group, Loader, Menu, NavLink, Text, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { Outlet, useNavigate, useRouterState } from '@tanstack/react-router'
import { useState } from 'react'

import { ApiError, errorText } from '../api/client'
import { useCareer, useSaveCareer } from '../api/hooks'
import { careerAbbr, careerDetail, careerName, careerSchool, careerTeam } from '../lib/career'
import { useDevice } from '../lib/device'
import { NAV, isBrowsePath, isWorldPath, type NavPath } from '../nav'
import StartPage from '../pages/StartPage'
import AdvanceSummary from './AdvanceSummary'
import BrowseShell from './BrowseShell'
import CoachSheets from './CoachSheets'
import ContinueButton from './ContinueButton'
import { Crest, MoreSheet, NavGlyph, type NavItem, TabBar } from './PhoneNav'
import VersionTag from './VersionTag'

// The frame around every page. With no career loaded (the server answers 409), or at /start, it is
// the start page alone, except for the world's pages (teams and players) and exhibition games, which
// have a light frame of their own (BrowseShell). With a career, a computer gets a header and a side menu; a phone gets
// a compact header, the tab bar at the bottom and a More sheet for the other pages. The header has
// Continue on every page (on a phone its menu holds Save too), and the frame shows what it played. The pages run
// edge to edge in the iPhone app, so the header clears the status bar and the tab bar the home
// indicator.
export default function Layout() {
  const [moreOpened, { toggle: toggleMore, close: closeMore }] = useDisclosure()
  const { phone } = useDevice()
  const career = useCareer()
  const saveCareer = useSaveCareer()
  const navigate = useNavigate()
  const path = useRouterState({ select: (s) => s.location.pathname })
  const [saved, setSaved] = useState(false)

  if (career.isPending) {
    return (
      <Center h="100dvh">
        <Loader />
      </Center>
    )
  }
  const noCareer = career.error instanceof ApiError && career.error.status === 409
  // Without a career the world's pages still work (if the server can't be reached, they say so).
  if (isBrowsePath(path) && !career.data) return <BrowseShell />
  if (noCareer || path === '/start' || !career.data) {
    return <StartPage hasCareer={!noCareer && !!career.data} error={noCareer ? null : career.error} />
  }

  const { meta, slot } = career.data
  const name = careerName(meta)
  const detail = careerDetail(meta)
  // The school's short form on the crest; the slot's number while the save doesn't name a school.
  const crest = careerAbbr(meta) ?? (careerSchool(meta) ? null : String(slot))
  const at = (to: NavPath) => {
    if (to === '/') return path === '/'
    if (to === '/world') return isWorldPath(path)
    if (to === '/schedule') return path.startsWith('/schedule') || path.startsWith('/games/') // a game opens from the schedule
    return path.startsWith(to)
  }
  const go = (to: NavPath) => {
    closeMore()
    void navigate({ to })
  }
  const items: NavItem<NavPath>[] = NAV.map((n) => ({ to: n.to, label: n.label, icon: n.icon, active: at(n.to) }))
  const tabs = items.filter((_, i) => NAV[i].tab)
  const more = items.filter((_, i) => !NAV[i].tab)
  const onSave = () =>
    saveCareer.mutate(undefined, {
      onSuccess: () => {
        setSaved(true)
        setTimeout(() => setSaved(false), 1500)
      },
    })
  const saveLabel = saved ? 'Saved' : 'Save'

  return (
    <AppShell
      header={{ height: phone ? 'calc(56px + env(safe-area-inset-top))' : 'calc(60px + env(safe-area-inset-top))' }}
      navbar={{ width: 220, breakpoint: 'sm', collapsed: { mobile: true } }}
      footer={phone ? { height: 58 } : undefined} // the tab bar (--cc-tabbar); Mantine adds the home indicator's inset
      padding={phone ? 'sm' : 'md'}
    >
      <AppShell.Header style={{ paddingTop: 'env(safe-area-inset-top)', paddingInline: 'env(safe-area-inset-left) env(safe-area-inset-right)' }}>
        <Group h="100%" px={phone ? 'sm' : 'md'} gap="sm" wrap="nowrap">
          <Crest name={name} abbr={crest} size={phone ? 36 : 40} mine />
          <div style={{ flex: 1, minWidth: 0 }}>
            <Title order={4} fz={phone ? 20 : 22} lh={1.1} lineClamp={1}>
              {name}
            </Title>
            {detail && (
              <Text size="xs" c="dimmed" truncate>
                {detail}
              </Text>
            )}
          </div>
          {!phone && (
            <Button variant="default" size="md" loading={saveCareer.isPending} onClick={onSave} style={{ flexShrink: 0 }}>
              {saveLabel}
            </Button>
          )}
          <ContinueButton
            extra={
              phone && (
                <Menu.Item onClick={onSave} disabled={saveCareer.isPending}>
                  {saveCareer.isPending ? 'Saving…' : saveLabel}
                </Menu.Item>
              )
            }
          />
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="sm">
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            label={n.label}
            leftSection={<NavGlyph icon={n.icon} />}
            rightSection={
              n.milestone && (
                <Badge size="xs" variant="default" c="dimmed">
                  {n.milestone}
                </Badge>
              )
            }
            active={at(n.to)}
            onClick={() => go(n.to)}
          />
        ))}
        <AppShell.Section mt="auto" pt="sm">
          <VersionTag />
        </AppShell.Section>
      </AppShell.Navbar>
      <AppShell.Main
        pb={phone ? 'calc(var(--app-shell-footer-offset, 0rem) + var(--app-shell-padding) + env(safe-area-inset-bottom))' : undefined}
        pr="calc(var(--app-shell-padding) + env(safe-area-inset-right))"
      >
        {saveCareer.error && (
          <Text c="red" mb="sm">
            {errorText(saveCareer.error)}
          </Text>
        )}
        <Outlet />
      </AppShell.Main>
      <AdvanceSummary team={careerTeam(meta)} />
      <CoachSheets />
      {phone && (
        <>
          <AppShell.Footer>
            <TabBar items={tabs} moreActive={moreOpened || more.some((m) => m.active)} onPick={go} onMore={toggleMore} />
          </AppShell.Footer>
          <MoreSheet opened={moreOpened} onClose={closeMore} items={more} onPick={go} footer={<VersionTag />} />
        </>
      )}
    </AppShell>
  )
}
