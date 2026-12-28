import { PageHeading } from '../components/ui'

/** For a form reached by its address with a key, or in a project, that can only read. */
export const NotAllowed = ({ title }: { title: string }) => (
  <>
    <PageHeading title={title} />
    <p>Nothing can be changed here, because the project is archived or your key can only read.</p>
  </>
)
