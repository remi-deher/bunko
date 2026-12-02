import { collapsed } from '../../state/shell.js';
import { Sidebar } from './Sidebar.jsx';
import { Topbar } from './Topbar.jsx';
import './AppShell.css';

/** Structure de l’application : barre latérale (rail sur tablette, onglets en bas sur mobile), barre haute, puis contenu. */
export function AppShell({ children }) {
  return (
    <>
      <a class="skip-link" href="#contenu">Aller au contenu</a>
      <div class={'shell' + (collapsed.value ? ' shell--rail' : '')}>
        <Sidebar />
        <div class="shell__col">
          <Topbar />
          <main id="contenu" class="shell__main">{children}</main>
        </div>
      </div>
    </>
  );
}
