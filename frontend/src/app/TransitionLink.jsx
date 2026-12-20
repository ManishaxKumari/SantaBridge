import { Link, NavLink } from 'react-router-dom'

/** Enable React Router's native view transition for in-app navigation. */
export function TransitionLink(props) {
  return <Link viewTransition {...props} />
}

export function TransitionNavLink(props) {
  return <NavLink viewTransition {...props} />
}
