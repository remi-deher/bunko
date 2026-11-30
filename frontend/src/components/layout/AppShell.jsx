import { Sidebar } from './Sidebar.jsx';
import './AppShell.css';

/** Structure de l’application : barre latérale (en bas sur mobile) et zone de contenu alignée en haut. */
export function AppShell({ children }) {
  return (
    <>
      <a class="skip-link" href="#contenu">Aller au contenu</a>
      <div class="shell">
        <Sidebar />
        <main id="contenu" class="shell__main">{children}</main>
      </div>
    </>
  );
}
