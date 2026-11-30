import { Brand } from './Brand.jsx';
import './AuthLayout.css';

/** Mise en page des écrans hors application (connexion, configuration initiale) : logo puis carte centrée. */
export function AuthLayout({ wide, children }) {
  return (
    <main class={'auth' + (wide ? ' auth--wide' : '')}>
      <Brand tone="light" />
      {children}
    </main>
  );
}
