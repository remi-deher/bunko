import './Panel.css';
import { cx } from '../../lib/util.js';

/** Surface encadrée. padding : md | lg ; as : élément HTML (section, aside, div…). */
export function Panel({ as: Tag = 'div', padding = 'lg', class: cls, children, ...rest }) {
  return <Tag class={cx(`panel panel--${padding}`, cls)} {...rest}>{children}</Tag>;
}
