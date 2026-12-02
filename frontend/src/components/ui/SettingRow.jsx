import './SettingRow.css';
import { cx } from '../../lib/util.js';

/** Groupe de réglages : titre, description, puis lignes <SettingRow> dans une carte. */
export function SettingsGroup({ id, title, description, children, class: cls }) {
  return (
    <section class={cx('settings-group', cls)} aria-labelledby={id}>
      <h2 id={id} class="settings-group__title">{title}</h2>
      {description && <p class="settings-group__desc">{description}</p>}
      <div class="settings-group__card">{children}</div>
    </section>
  );
}

/** Une ligne de réglage : titre et explication à gauche, contrôle à droite, contenu déplié (formulaire) en dessous. */
export function SettingRow({ title, description, control, children, class: cls }) {
  return (
    <div class={cx('setting-row', cls)}>
      <div class="setting-row__text">
        <b>{title}</b>
        {description && <span>{description}</span>}
      </div>
      {control && <div class="setting-row__control">{control}</div>}
      {children && <div class="setting-row__extra">{children}</div>}
    </div>
  );
}
