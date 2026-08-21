import { useState } from 'react'
import { useI18n } from '../i18n'
import { CompaniesSection } from './CompaniesSection'
import { PropertiesSection } from './PropertiesSection'
import { PoliciesSection } from './PoliciesSection'
import { ReservationsSection } from './ReservationsSection'
import { UsersSection } from './UsersSection'

type Section = 'properties' | 'policies' | 'reservations' | 'users' | 'companies'

const SECTIONS: Section[] = [
  'properties',
  'policies',
  'reservations',
  'users',
  'companies',
]

export function AdminView() {
  const { m } = useI18n()
  const [section, setSection] = useState<Section>('properties')

  const labels: Record<Section, string> = {
    companies: m.admin.sectionCompanies,
    properties: m.admin.sectionProperties,
    policies: m.admin.sectionPolicies,
    reservations: m.admin.sectionReservations,
    users: m.admin.sectionUsers,
  }

  return (
    <div className="stack">
      <nav className="admin-nav" role="tablist">
        {SECTIONS.map((s) => (
          <button
            key={s}
            type="button"
            role="tab"
            className="tab"
            aria-selected={section === s}
            onClick={() => setSection(s)}
          >
            {labels[s]}
          </button>
        ))}
      </nav>

      {section === 'companies' && <CompaniesSection />}
      {section === 'properties' && <PropertiesSection />}
      {section === 'policies' && <PoliciesSection />}
      {section === 'reservations' && <ReservationsSection />}
      {section === 'users' && <UsersSection />}
    </div>
  )
}
