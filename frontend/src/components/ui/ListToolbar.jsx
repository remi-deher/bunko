import { Menu } from './Menu.jsx';
import { FilterChips } from './FilterChips.jsx';
import { SearchField } from './SearchField.jsx';
import { Segmented } from './Segmented.jsx';
import { Select } from './Field.jsx';
import './ListToolbar.css';

/**
 * Barre d’outils d’une liste, collée en haut pendant le défilement : recherche, tri, choix d’affichage, puis filtres.
 * Chaque bloc est facultatif. search : props de SearchField ; sort : { id, label, value, options, onChange } ;
 * view : { label, value, options, onChange } ; filters : { label, value, options, onChange }.
 * Sur petit écran, le tri devient un menu à icône.
 */
export function ListToolbar({ search, sort, view, filters }) {
  return (
    <div class="list-toolbar">
      <div class="list-toolbar__row">
        {search && <SearchField {...search} />}
        {sort && <>
          <div class="list-toolbar__sort">
            <label class="sr-only" for={sort.id}>{sort.label}</label>
            <Select id={sort.id} value={sort.value} onChange={e => sort.onChange(e.currentTarget.value)} options={sort.options} />
          </div>
          <div class="list-toolbar__sort-menu">
            <Menu label={sort.label} title={sort.label} icon="sort" iconOnly
              items={sort.options.map(o => ({ label: o.label, checked: o.value === sort.value, onSelect: () => sort.onChange(o.value) }))} />
          </div>
        </>}
        {view && <Segmented label={view.label} iconOnly options={view.options} value={view.value} onChange={view.onChange} />}
      </div>
      {filters && <FilterChips label={filters.label} value={filters.value} onChange={filters.onChange} options={filters.options} />}
    </div>
  );
}
