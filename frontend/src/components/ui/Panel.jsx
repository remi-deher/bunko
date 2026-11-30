import './Panel.css';

/** Surface encadrée. padding : md | lg ; as : élément HTML (section, aside, div…). */
export function Panel({ as: Tag = 'div', padding = 'lg', class: cls, children, ...rest }) {
  return <Tag class={`panel panel--${padding}` + (cls ? ' ' + cls : '')} {...rest}>{children}</Tag>;
}
