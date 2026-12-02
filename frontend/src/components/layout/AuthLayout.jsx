import { Brand } from './Brand.jsx';
import './AuthLayout.css';

/** Mise en page des écrans hors application (connexion, configuration initiale) : une carte centrée sobre (logo, puis contenu). */
export function AuthLayout({ wide, children }) {
  return (
    <main class={'auth' + (wide ? ' auth--wide' : '')}>
      <div class="auth__card">
        <Brand tone="light" />
        {children}
      </div>
    </main>
  );
}
