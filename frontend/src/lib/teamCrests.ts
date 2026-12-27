// The ids travel with the team and its tournament entries. Keep old ids stable.
export const crests = [
  { id: 'star', label: 'Полярная звезда', field: '#18429c', metal: '#ffdc78' },
  { id: 'tower', label: 'Башня', field: '#b22642', metal: '#fff4db' },
  { id: 'stag', label: 'Олень', field: '#066556', metal: '#ffe289' },
  { id: 'ship', label: 'Ладья', field: '#0a598f', metal: '#fff6dc' },
  { id: 'fox', label: 'Лисица', field: '#b64516', metal: '#fff3d4' },
  { id: 'oak', label: 'Дуб', field: '#257044', metal: '#f9df84' },
  { id: 'bear', label: 'Медведь', field: '#802849', metal: '#ffe9bb' },
  { id: 'sun', label: 'Солнце', field: '#a02628', metal: '#ffda65' },
  { id: 'falcon', label: 'Сокол', field: '#5640a5', metal: '#ffefbc' },
  { id: 'snowflake', label: 'Снежинка', field: '#1477a7', metal: '#efffff' },
  { id: 'bee', label: 'Пчела', field: '#292b52', metal: '#ffdd6d' },
  { id: 'anchor', label: 'Якорь', field: '#075568', metal: '#e5faff' },
  { id: 'comet', label: 'Комета', field: '#6b3088', metal: '#fcdeff' },
  { id: 'pine', label: 'Ель', field: '#13545c', metal: '#fbf7df' },
  { id: 'sword', label: 'Меч', field: '#842439', metal: '#fff5d5' },
  { id: 'horse', label: 'Конь', field: '#3e4191', metal: '#ffd576' },
  { id: 'orange', label: 'Мандарин', field: '#00604e', metal: '#ffc34c' },
  { id: 'owl', label: 'Филин', field: '#502880', metal: '#fff4d8' },
  { id: 'mountains', label: 'Вершины', field: '#185981', metal: '#ecfbff' },
  { id: 'squirrel', label: 'Белка', field: '#aa3820', metal: '#ffd379' },
] as const;

export type CrestId = (typeof crests)[number]['id'];

export function crestById(id?: string | null) {
  return crests.find((crest) => crest.id === id);
}

export function suggestedCrest(teams: { crest?: string | null }[]) {
  const used = new Set(teams.map((team) => team.crest));
  return crests.find((crest) => !used.has(crest.id))?.id;
}

export function shieldNumber(id?: string | null) {
  return id?.match(/^shield-([1-9]\d{0,3})$/)?.[1];
}

export function crestOwners(teams: { id: string; crest?: string | null; name: string }[], ownId?: string) {
  const owners = new Map<string, string>();
  for (const team of teams) {
    if (team.crest && team.id !== ownId && crestById(team.crest)) owners.set(team.crest, team.name);
  }
  return owners;
}
