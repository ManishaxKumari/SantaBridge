import { TransitionLink as Link } from '../app/TransitionLink.jsx'
import { PageHead } from '../app/ui.jsx'
import BrandLogo from '../brand/BrandLogo.jsx'

export default function NotFound() {
  return (
    <div className="narrow">
      <BrandLogo variant="icon" tone="gold" />
      <PageHead eyebrow="404" title="Lost in the snow">
        <p>That page doesn’t exist.</p>
      </PageHead>
      <Link className="btn btn-primary" to="/events">
        Back to your exchanges
      </Link>
    </div>
  )
}
