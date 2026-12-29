<template>
  <section class="agp-grid competition-page" :class="{ 'series-page': isSeries }">
    <header class="competition-page-heading">
      <div>
        <RouterLink
          v-if="competition?.lobby_id"
          :to="{ name: 'lobby', params: { lobbyId: competition.lobby_id }, query: isSeries ? { tab: 'series' } : {} }"
          class="small"
        >← К лобби</RouterLink>
        <h1>{{ competition?.title || 'Турнир' }}</h1>
        <p v-if="competition && isSeries" class="text-muted mb-0">
          {{ competition.entrants.length }} {{ countWord(competition.entrants.length, 'команда', 'команды', 'команд') }}
          · по {{ Math.min(competition.match_size, competition.entrants.length) }} в матче · серия со сменой позиций
        </p>
        <p v-else-if="competition" class="text-muted mb-0">
          {{ competition.entrants.length }} {{ countWord(competition.entrants.length, 'участник', 'участника', 'участников') }}
          · {{ competitionMatchBoundsLabel }} в матче · {{ competition.tie_break_policy === 'replay_then_shared' ? 'до 3 партий' : competition.advancement_top_k === 1 ? 'проходит один' : `проходят ${competition.advancement_top_k}` }}
        </p>
      </div>
    </header>

    <LoadingSkeleton v-if="isLoading" :count="2" layout="list" label="Загрузка соревнования…" />
    <article v-else-if="errorMessage" class="agp-card p-4 text-danger">{{ errorMessage }}</article>

    <template v-else-if="competition">
      <article class="agp-card p-3 competition-command-center">
        <div class="competition-command-main">
          <div v-if="competition.winner_team_ids.length" class="cup-winners">
            <AppIcon name="trophy" />
            <span>{{ competition.winner_team_ids.length === 1 ? 'Победитель' : 'Победители' }}</span>
            <strong v-for="teamId in competition.winner_team_ids" :key="teamId">
              <TeamCrest :symbol="competition.participant_crests?.[teamId]" />{{ teamName(teamId) }}
            </strong>
          </div>
          <div class="competition-status-line">
            <span class="agp-pill" :class="competitionStatusToneClass">{{ competitionStatusLabel }}</span>

            <span v-if="canModerate" class="agp-pill agp-pill--neutral">код: {{ competitionCodePolicyLabel(competition.code_policy) }}</span>
          </div>
          <div v-if="unresolvedTies" class="competition-warning" role="status">
            {{ tieHint(unresolvedTies, competition.advancement_top_k, canModerate) }}
          </div>
          <div v-if="competition.pending_reason && (!unresolvedTies || competition.pending_reason.startsWith('Сбой'))" class="competition-warning mt-2">
            <span class="fw-semibold">Ожидает решения:</span> {{ competition.pending_reason }}
          </div>
          <p v-if="!beforeSeriesResults" class="competition-progress mb-0">{{ competitionProgressLabel }}<span v-if="competition.status === 'draft'"> · готовы {{ readyEntrantsCount }}<template v-if="bannedEntrantsCount"> · ограничены {{ bannedEntrantsCount }}</template></span></p>
        </div>
        <CompetitionShowLink :competition="competition" :staff="canModerate" />
        <div v-if="!competition.hosted_show && competition.status === 'running' && competition.rounds.find(r => r.round_index === competition?.current_round_index)?.status === 'finished'" class="arena-next-round"><button v-if="canModerate" class="btn btn-primary" :disabled="!canAdvance" @click="advanceCurrentCompetition">Запустить следующий раунд</button><span v-else class="text-muted">Ⅱ Ожидаем преподавателя</span></div>
        <button v-if="canModerate && competition.status === 'completed'" class="btn btn-primary" :disabled="!canFinish" @click="finishCurrentCompetition">{{ competition.lobby_id ? 'Завершить и переместить в архив' : 'Завершить турнир' }}</button>
        <button v-if="canModerate && ['draft','paused'].includes(competition.status) && !competition.pending_reason" class="btn btn-primary" :disabled="!canStart || isStarting" @click="startCurrentCompetition">{{ competition.status === 'paused' ? 'Продолжить турнир' : 'Начать турнир' }}</button>
        <ActionMenu v-if="canModerate && competitionMenuItems.length" label="Действия турнира" :items="competitionMenuItems" @select="handleCompetitionMenu" />
      </article>

      <CompetitionBroadcast v-if="competition.broadcast" :competition="competition" />

      <LineupDesk v-if="competition.lineup_rules" :competition="competition" />
      <details v-if="beforeSeriesResults" class="series-preview agp-card">
        <summary>
          {{ competition.entrants.length }} {{ countWord(competition.entrants.length, 'команда', 'команды', 'команд') }} ·
          0 из {{ seriesMatches.length }} {{ countWord(seriesMatches.length, 'матча', 'матчей', 'матчей') }}
        </summary>
        <SeriesTable :competition="competition" />
      </details>
      <SeriesTable v-else-if="isSeries" :competition="competition" />
      <nav v-if="competition.format !== 'balanced_series'" class="competition-tabs" aria-label="Соревнование">
        <button :class="{ active: view === 'rounds' && detailPane === 'matches' }" @click="view = 'rounds'; detailPane = 'matches'">Матчи</button>
        <button :class="{ active: view === 'bracket' && detailPane === 'matches' }" @click="view = 'bracket'; detailPane = 'matches'">Сетка</button>
        <button :class="{ active: detailPane === 'table' }" @click="detailPane = 'table'">Таблица</button>
        <RouterLink v-if="competition.lobby_id" :to="{ name: 'lobby', params: { lobbyId: competition.lobby_id }, query: { tab: 'archive' } }">Архив</RouterLink>
      </nav>

      <article class="agp-card p-3 competition-settings-card" v-if="competition.status === 'draft' && canModerate">
        <div class="d-flex justify-content-between align-items-center mb-2">
          <h2 class="h6 mb-0">Настройки соревнования</h2>
          <div class="d-flex gap-2">
            <button class="btn btn-sm btn-outline-secondary" :disabled="isSavingDraftSettings" @click="resetDraftSettings">
              Сбросить
            </button>
            <button class="btn btn-sm btn-dark" :disabled="!canSaveDraftSettings || isSavingDraftSettings" @click="saveDraftSettings">
              {{ isSavingDraftSettings ? 'Сохранение...' : 'Сохранить' }}
            </button>
          </div>
        </div>
        <div class="row g-3">
          <div class="col-md-4">
            <label class="form-label small">Название</label>
            <input v-model.trim="draftTitle" class="form-control" />
          </div>
          <div class="col-md-3">
            <label class="form-label small">Разрешение ничьей</label>
            <select v-model="draftTieBreakPolicy" class="form-select mono">
              <option value="manual">Ручное решение</option>
              <option value="shared_advancement">Пропустить всех с равным результатом</option>
              <option v-if="gameProfile(gameSlug).replayDraws" value="replay_then_shared">До 3 партий, затем проходят оба</option>
            </select>
          </div>
          <div class="col-md-3">
            <label class="form-label small">Политика кода</label>
            <select v-model="draftCodePolicy" class="form-select">
              <option value="locked_on_start">Заблокировать на старте</option>
              <option value="allowed_between_matches">Разрешить между матчами</option>
              <option value="locked_on_registration">Заблокировать при регистрации</option>
            </select>
          </div>
          <div class="col-md-1">
            <label class="form-label small">Игроков</label>
            <input
              v-model.number="draftMatchSize"
              class="form-control mono"
              type="number"
              :min="competition?.min_match_size ?? 2"
              max="64"
            />
          </div>
          <div class="col-md-2">
            <label class="form-label small">Проходят</label>
            <input v-model.number="draftAdvancementTopK" class="form-control mono" type="number" min="1" max="64" />
          </div>
          <div class="col-md-4">
            <CompetitionPresentationPicker v-model="draftPresentationMode" />
          </div>
        </div>
        <div class="small text-muted mt-2">
          Число проходящих дальше не может быть больше размера матча.
        </div>
      </article>

      <div v-if="detailPane === 'matches'" class="arena-tournament-filters"><label><span class="visually-hidden">Показать матчи</span><select v-model="matchScope" class="form-select"><option value="all">Все матчи</option><option value="mine">Мои матчи</option></select></label><label><span class="visually-hidden">Участник</span><select v-model="matchParticipant" class="form-select"><option value="">Все участники</option><option v-for="entrant in competition.entrants" :key="entrant.team_id" :value="entrant.team_id">{{ teamName(entrant.team_id) }}</option></select></label></div>
      <div class="competition-focus-layout" :class="{ 'competition-focus-layout--matches': detailPane === 'matches' && competition.status !== 'draft', 'competition-focus-layout--table': detailPane === 'table' }">
        <article v-if="competition.status === 'draft'" class="agp-card p-3 competition-section-card competition-participants-card">
          <h2 class="h6">Участники</h2>
          <label v-if="canModerate" class="form-label small">Игрок для регистрации</label>
          <select v-if="canModerate" v-model="selectedTeamId" class="form-select mb-3">
            <option value="">Выберите игрока</option>
            <option v-for="team in teamsByGame" :key="team.team_id" :value="team.team_id">
              {{ team.name }}
            </option>
          </select>

          <div class="competition-entrant-list">
            <div v-for="entrant in competition.entrants" :key="entrant.team_id" class="competition-entrant-row">
              <div>
                <strong>{{ teamName(entrant.team_id) }}</strong>
                <span v-if="canModerate && entrant.blocker_reason" class="small text-muted">{{ entrant.blocker_reason }}</span>
              </div>
              <span class="agp-pill" :class="entrantStatusToneClass(entrant)">
                {{ entrantStatusLabel(entrant) }}
              </span>
              <ActionMenu v-if="canModerate" :label="`Действия участника ${teamName(entrant.team_id)}`" :items="entrantMenu(entrant)" @select="handleEntrantMenu(entrant, $event)" />
            </div>
            <div v-if="competition.entrants.length === 0" class="text-muted small">Пока нет зарегистрированных игроков.</div>
          </div>
        </article>

        <article v-if="competitionLeaderboard.length" v-show="detailPane === 'table'" class="agp-card competition-leaderboard competition-results-table">
          <table class="table align-middle mb-0"><thead><tr><th>#</th><th>Участник</th><th class="text-end">Победы</th><th class="text-end">Поражения</th><th class="text-end">Ничьи</th><th class="text-end">Очки</th><th v-if="canModerate"></th></tr></thead><tbody>
            <tr v-for="(stat, index) in competitionLeaderboard" :key="stat.team_id" :class="{ 'competition-result-winner': competition.winner_team_ids.includes(stat.team_id) }"><td>{{ leaderboardPlace(index) }}</td><td>{{ stat.name }}<span v-if="competition.winner_team_ids.includes(stat.team_id)" class="small text-muted"> · победитель</span></td><td class="text-end">{{ stat.wins }}</td><td class="text-end">{{ stat.losses }}</td><td class="text-end">{{ stat.draws }}</td><td class="text-end font-monospace">{{ scoreLabel(stat.points) }}</td><td v-if="canModerate"><ActionMenu v-for="entrant in competition.entrants.filter(e => e.team_id === stat.team_id)" :key="entrant.team_id" compact :label="`Действия участника ${stat.name}`" :items="entrantMenu(entrant)" @select="handleEntrantMenu(entrant, $event)" /></td></tr>
          </tbody></table>
        </article>

        <article class="agp-card p-3 competition-section-card competition-rounds-card" v-if="view === 'rounds'" v-show="detailPane === 'matches'">
          <div class="competition-section-title">
            <h2 class="h6 mb-0">{{ isSeries ? 'Матчи серии' : 'Раунды и матчи' }}</h2>
            <span v-if="!isSeries" class="small text-muted">{{ competition.rounds.length }} {{ countWord(competition.rounds.length, 'раунд', 'раунда', 'раундов') }}</span>
          </div>
          <div class="d-flex flex-column gap-3">
            <article
              v-for="round in filteredRounds"
              :key="round.round_index"
              :class="isSeries ? 'series-round' : 'agp-card-soft p-3'"
            >
              <div v-if="!isSeries || competition.rounds.length > 1" class="d-flex justify-content-between align-items-center mb-2">
                <div class="fw-semibold">
                  Раунд {{ round.round_index }}
                </div>
                <span class="badge text-bg-light">{{ roundStatusLabel(round.status) }}</span>
              </div>
              <div :class="isSeries ? 'series-grid' : 'd-flex flex-column gap-3'">
                <CompetitionMatchCard
                  v-for="match in round.matches"
                  :key="match.match_id"
                  class="competition-match-card"
                  :class="{ 'upcoming-match': match.match_id === upcomingMatchId }"
                  :match="match"
                  :number="matchNumber(match)"
                  :can-moderate="canModerate"
                  :is-advancing="isAdvancing"
                  @resolve="openTieDialog"
                  @retry="retryMatch"
                  :status="match.match_id === upcomingMatchId ? 'Ближайший матч' : matchStatusLabel(match)"
                >
                  <div v-if="!isSeries && match.status !== 'awaiting_tiebreak'" class="small text-muted mb-1">
                    {{ match.replay_match_id ? 'Ничья · назначена переигровка' : `${competitionMatchIsDraw(match) ? 'Ничья · ' : ''}Проходят дальше: ${match.advanced_team_ids.length || competition.advancement_top_k} из ${match.team_ids.length}` }}
                  </div>
                  <MatchRoster :crests="competition.participant_crests" :team-ids="match.team_ids" :name-for="teamName" :scores="competitionMatchScores(match, competitionRuns)" :advanced="match.advanced_team_ids" :my-team-id="sharedTeamId ?? teamsByGame.find(team => team.captain_user_id === sessionStore.nickname)?.team_id" />
                  <div v-if="Object.keys(match.series_scores_by_team ?? {}).length && (match.attempt_number ?? 1) > 1" class="small text-muted mt-2">Счёт серии: {{ Object.entries(match.series_scores_by_team ?? {}).map(([team, score]) => `${teamName(team)} — ${score.toLocaleString('ru-RU')}`).join(' · ') }}</div>
                  <div class="small text-muted mt-2" v-if="match.tie_break_reason?.startsWith('Сбой')">
                    {{ match.tie_break_reason }}
                  </div>
                </CompetitionMatchCard>
              </div>
            </article>
            <div class="small text-muted" v-if="competition.rounds.length === 0">
              Раунды пока не созданы.
            </div>
            <p v-else-if="!filteredRounds.length" class="small text-muted mb-0">
              По этим условиям матчей нет.
              <button type="button" class="btn btn-link btn-sm" @click="matchScope = 'all'; matchParticipant = ''">
                Сбросить фильтры
              </button>
            </p>
          </div>
        </article>

        <article class="agp-card p-3 competition-section-card competition-rounds-card" v-else v-show="detailPane === 'matches'">
          <div class="competition-section-title">
            <h2 class="h6 mb-0">Сетка</h2>
            <span class="small text-muted">{{ competition.rounds.length }} {{ countWord(competition.rounds.length, 'раунд', 'раунда', 'раундов') }}</span>
          </div>
          <div v-if="isBracketPrimaryCompatible" class="d-flex gap-3 flex-wrap">
            <article
              v-for="round in filteredRounds"
              :key="`bracket-${round.round_index}`"
              class="competition-bracket-round p-3"
            >
              <div class="fw-semibold mb-2">
                {{ competition.winner_team_ids.length && round.round_index === competition.rounds.at(-1)?.round_index ? 'Финал' : 'Раунд ' + round.round_index }}
              </div>
              <div class="d-flex flex-column gap-2">
                <CompetitionMatchCard
                  v-for="match in round.matches"
                  :key="match.match_id"
                  class="competition-bracket-node"
                  :status="matchStatusLabel(match)"
                  :class="{ 'winner-path': match.advanced_team_ids.some(id => competition?.winner_team_ids.includes(id)) }"
                  :match="match"
                  :number="matchNumber(match)"
                  :can-moderate="canModerate"
                  :is-advancing="isAdvancing"
                  @resolve="openTieDialog"
                  @retry="retryMatch"
                >
                  <MatchRoster :crests="competition.participant_crests" :team-ids="match.team_ids" :name-for="teamName"
                    :scores="competitionMatchScores(match, competitionRuns)" :advanced="match.advanced_team_ids" />
                  <div v-if="match.advanced_team_ids.length" class="small mt-1 text-success">
                    <template v-if="competitionMatchIsDraw(match)">Ничья · </template>
                    {{ match.advanced_team_ids.some(id => competition?.winner_team_ids.includes(id)) && round.round_index === competition.rounds.at(-1)?.round_index ? 'Победа' : 'Дальше →' }}
                    {{ match.advanced_team_ids.map(teamName).join(', ') }}
                  </div>
                </CompetitionMatchCard>
              </div>
            </article>
          </div>
          <div v-else class="competition-bracket-round p-3">
            <div class="fw-semibold mb-2">Матчи с несколькими участниками</div>
            <div class="small text-muted mb-2">
              Для текущих настроек удобнее смотреть раунды списком.
            </div>
            <div class="d-flex flex-column gap-2">
              <div
                v-for="round in filteredRounds"
                :key="`multi-round-${round.round_index}`"
                class="competition-bracket-node"
              >
                <div class="fw-semibold small mb-1">Раунд {{ round.round_index }}</div>
                <CompetitionMatchCard
                  v-for="match in round.matches"
                  :key="match.match_id"
                  class="competition-bracket-node-inner"
                  :status="matchStatusLabel(match)"
                  :match="match"
                  :number="matchNumber(match)"
                  :can-moderate="canModerate"
                  :is-advancing="isAdvancing"
                  @resolve="openTieDialog"
                  @retry="retryMatch"
                >
                  <div class="small text-muted">Проходят дальше: {{ competition.advancement_top_k }}</div>
                  <MatchRoster :crests="competition.participant_crests" :team-ids="match.team_ids" :name-for="teamName" :scores="competitionMatchScores(match, competitionRuns)" :advanced="match.advanced_team_ids" :my-team-id="sharedTeamId ?? teamsByGame.find(team => team.captain_user_id === sessionStore.nickname)?.team_id" />
                  <div class="small text-muted">
                    прошли дальше: {{ match.advanced_team_ids.map((teamId) => teamName(teamId)).join(', ') || '—' }}
                  </div>
                </CompetitionMatchCard>
              </div>
            </div>
          </div>
        </article>
      </div>

      <details v-if="canModerate" class="agp-card p-3 competition-section-card competition-admin-details">
        <summary>
          <span>Администрирование и проверки</span>
          <small>
            {{ competitionRuns.length }} {{ countWord(competitionRuns.length, 'запуск', 'запуска', 'запусков') }} ·
            {{ comparisons.students.length }} {{ countWord(comparisons.students.length, 'совпадение', 'совпадения', 'совпадений') }} у участников
            <template v-if="comparisons.bots.length"> · с ботами {{ comparisons.bots.length }}</template>
          </small>
        </summary>

        <section class="competition-admin-subsection">
        <h2 class="h6">Запуски соревнования</h2>
        <table class="table align-middle mb-0 competition-table">
          <thead>
            <tr>
              <th>Игрок</th>
              <th>Статус</th>
              <th>Причина</th>
              <th>Повтор</th>
              <th>Детали</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="run in competitionRuns" :key="run.run_id">
              <td>{{ teamName(run.team_id) }}</td>
              <td>{{ runStatusLabel(run.status) }}</td>
              <td><RunReasonBadge :reason="run.error_message" /></td>
              <td>
                <RouterLink class="btn btn-sm btn-outline-secondary" :to="`/runs/${run.run_id}/watch`">
                  Смотреть
                </RouterLink>
              </td>
              <td>
                <details class="small">
                  <summary class="text-muted">Технический ID</summary>
                  <span class="mono small">{{ run.run_id }}</span>
                </details>
              </td>
              <td class="text-end">
                <button class="btn btn-sm btn-outline-dark" :aria-expanded="inspectedRunId === run.run_id" @click="inspectRunReplay(run.run_id, $event)">
                  Инспектор
                </button>
              </td>
            </tr>
            <tr v-if="competitionRuns.length === 0">
              <td colspan="6" class="text-muted small">Пока нет запусков соревнования.</td>
            </tr>
          </tbody>
        </table>
        </section>

        <CompetitionReplayInspector
          v-if="inspectedRun" :key="inspectedRun.run_id"
          class="competition-admin-subsection" id="competition-inspector" tabindex="-1"
          :run="inspectedRun" :name="teamName(inspectedRun.team_id)"
          :status="runStatusLabel(inspectedRun.status)" :score="inspectedScore"
          @close="closeInspector"
        />

        <section class="competition-admin-subsection">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
          <div>
            <h2 class="h6 mb-0">Проверка схожести решений</h2>
            <div class="small text-muted">Сходство кода само по себе не доказывает списывание. Новые запуски проверяются автоматически.</div>
            <label v-if="comparisons.bots.length" class="bot-filter">
              <input v-model="includeBots" type="checkbox" /> Включая ботов · {{ comparisons.bots.length }}
            </label>
          </div>
          <div class="d-flex align-items-center gap-2">
            <label class="small text-muted" for="antiplag-threshold">Порог (0–1)</label>
            <input
              id="antiplag-threshold"
              v-model.number="antiplagThreshold"
              class="form-control form-control-sm mono"
              style="width: 7rem"
              type="number"
              min="0"
              max="1"
              step="0.01"
            />
            <button class="btn btn-sm btn-outline-dark" :disabled="isCheckingAntiplag || !canModerate" @click="runAntiplagiarismCheck">
              {{ isCheckingAntiplag ? 'Проверка...' : 'Обновить' }}
            </button>
          </div>
        </div>

        <table class="table align-middle mb-0 competition-table">
          <thead>
            <tr>
              <th>Игрок A</th>
              <th>Игрок B</th>
              <th>Роль</th>
              <th>схожесть</th>
              <th>Повторы</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="warning in visibleComparisons" :key="warning.warning_id">
              <td>{{ teamName(warning.team_a_id) }} <small v-if="botIds.has(warning.team_a_id) && !teamName(warning.team_a_id).startsWith('Бот ')" class="agp-pill agp-pill--neutral">Бот</small></td>
              <td>{{ teamName(warning.team_b_id) }} <small v-if="botIds.has(warning.team_b_id) && !teamName(warning.team_b_id).startsWith('Бот ')" class="agp-pill agp-pill--neutral">Бот</small></td>
              <td class="mono small">{{ warning.slot_key }}</td>
              <td class="mono small">{{ percent.format(warning.similarity) }}</td>
              <td>
                <div class="d-flex gap-2 flex-wrap align-items-center">
                  <RouterLink class="btn btn-sm btn-outline-secondary" :aria-label="'Повтор A · ' + teamName(warning.team_a_id)" :to="`/runs/${warning.run_a_id}/watch`">A</RouterLink>
                  <RouterLink class="btn btn-sm btn-outline-secondary" :aria-label="'Повтор B · ' + teamName(warning.team_b_id)" :to="`/runs/${warning.run_b_id}/watch`">B</RouterLink>
                  <details class="small">
                    <summary class="text-muted">Технические ID</summary>
                    <div class="mono small">{{ warning.run_a_id }}</div>
                    <div class="mono small">{{ warning.run_b_id }}</div>
                  </details>
                </div>
              </td>
            </tr>
            <tr v-if="!visibleComparisons.length">
              <td colspan="5" class="text-muted small">{{ comparisons.bots.length ? 'Совпадения только с демонстрационными ботами. Они используют готовый пример кода.' : 'Совпадений выше порога нет.' }}</td>
            </tr>
          </tbody>
        </table>
        </section>
      </details>
    </template>
    <Teleport to="body">
      <div v-if="tieDialog" class="arena-modal-backdrop" @click.self="tieDialog = null">
        <form class="agp-card arena-tie-dialog" role="dialog" aria-modal="true" aria-labelledby="arena-tie-title"
          aria-describedby="tie-context" v-dialog-focus="() => tieDialog = null" @submit.prevent="applyTieDecision">
          <h2 class="h5 mb-0" id="arena-tie-title">Кто проходит дальше?</h2>
          <p id="tie-context" class="small mb-0">
            Матч {{ matchNumber(tieDialog) }} ·
            <template v-if="tieDialog.team_ids.length === 2">{{ tieDialog.team_ids.map(id => matchScoreLabel(tieScores[id] ?? null)).join(' против ') }} · </template>
            {{ tieLimit === 1 ? 'проходит один' : 'мест — ' + tieLimit }}
          </p>
          <span v-if="tieLimit > 1" role="status">Выбрано {{ tieSelected.length }} из {{ tieLimit }}</span>
          <label v-for="id in tieDialog.team_ids" :key="id">
            <input v-if="tieLimit === 1" v-model="tieSingle" type="radio" name="winner" :value="id" />
            <input v-else v-model="tieSelected" type="checkbox" :value="id"
              :disabled="tieSelected.length >= tieLimit && !tieSelected.includes(id)" />
            {{ teamName(id) }}
            <strong v-if="tieDialog.team_ids.length > 2" class="ms-auto">{{ matchScoreLabel(tieScores[id] ?? null) }}</strong>
          </label>
          <p v-if="tieError" role="alert" class="text-danger mb-0">{{ tieError }}</p>
          <footer>
            <button class="btn btn-outline-secondary" type="button" @click="tieDialog = null">Отмена</button>
            <button class="btn btn-primary" :disabled="tieSelected.length !== tieLimit || isAdvancing">Подтвердить</button>
          </footer>
        </form>
      </div>
    </Teleport>
  </section>
</template>

<script setup lang="ts">
import { gameProfile } from '../lib/gameProfile';
import CompetitionPresentationPicker from '../components/CompetitionPresentationPicker.vue';
import { showStatus } from '../lib/competitionShow';
import LineupDesk from '../components/LineupDesk.vue';
import CompetitionShowLink from '../components/CompetitionShowLink.vue';
import ActionMenu, { type ActionMenuItem } from "../components/ActionMenu.vue";
import { isMatchDraw, matchScoreLabel } from '../lib/matchOutcome';
import { competitionMatchScores, leadingTeams, requiresTieDecision, splitComparisons, tieHint } from '../lib/competitionPresentation';
import CompetitionReplayInspector from '../components/CompetitionReplayInspector.vue';
import CompetitionMatchCard from '../components/CompetitionMatchCard.vue';
import MatchRoster from '../components/MatchRoster.vue';
import CompetitionBroadcast from '../components/CompetitionBroadcast.vue';
import LoadingSkeleton from '../components/LoadingSkeleton.vue';
import { statusPillClass } from '../lib/statusTone';
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { onBeforeRouteLeave, RouterLink, useRoute, useRouter } from 'vue-router';
import { matchFilters, matchQuery, rememberMatchList, takeMatchPosition } from '../lib/competitionFilters';

import RunReasonBadge from '../components/RunReasonBadge.vue';
import {
  advanceCompetition,
  checkCompetitionAntiplagiarism,
  createTeam,
  patchCompetition,
  resolveCompetitionMatchTie,
  retryCompetitionMatch,
  setCompetitionEntrantBan,
  setCompetitionEntrantNotReady,
  getCompetition,
  getGame,
  listCompetitionRuns,
  listTeamsByGame,
  getLobby,
  pauseCompetition,
  registerCompetitionTeam,
  unregisterCompetitionTeam,
  finishCompetition,
  startCompetition,
  type StreamEnvelopeDto,
  type AntiplagiarismWarningDto,
  type CompetitionCodePolicy,
  type CompetitionDto,
  type CompetitionPresentationMode,
  type CompetitionEntrantDto,
  type CompetitionMatchDto,
  type CompetitionRoundStatus,
  type CompetitionRunItemDto,
  type TeamDto,
  type TieBreakPolicy,
} from '../lib/api';
import { createResilientSSE } from '../lib/resilientSSE';
import { countWord } from '../lib/countWord';
import AppIcon from '../components/AppIcon.vue';
import TeamCrest from '../components/TeamCrest.vue';
import SeriesTable from '../components/SeriesTable.vue';
import { useSessionStore } from '../stores/session';

interface CompetitionTeamStatRow {
  team_id: string;
  name: string;
  wins: number;
  losses: number;
  draws: number;
  points: number;
}

const gameSlug = ref('');
const route = useRoute();
const sessionStore = useSessionStore();
const view = ref<'rounds' | 'bracket'>('rounds');
const competition = ref<CompetitionDto | null>(null);
const teamsByGame = ref<TeamDto[]>([]);
const detailPane = ref<'matches' | 'table'>('matches');
const sharedTeamId = ref<string | null>(null);
const isSeries = computed(() => competition.value?.format === 'balanced_series');
const seriesMatches = computed(() => competition.value?.rounds.flatMap(round => round.matches) ?? []);
const unresolvedTies = computed(() => seriesMatches.value.filter(requiresTieDecision).length);
const beforeSeriesResults = computed(() => isSeries.value && !!competition.value?.hosted_show &&
  seriesMatches.value.length > 0 && !seriesMatches.value.some(isResolvedCompetitionMatch));
const upcomingMatchId = computed(() => beforeSeriesResults.value && competition.value?.hosted_show?.phase === 'intro'
  ? competition.value.hosted_show.match_id : undefined);
const router = useRouter();
const filters = matchFilters(route.query);
const matchScope = ref(filters.scope);
const matchParticipant = ref(filters.participant);
onBeforeRouteLeave((to, from) => {
  if (to.name === 'run-watch') rememberMatchList(from.fullPath, window.scrollY);
});
const filteredRounds = computed(() => (competition.value?.rounds ?? []).map(round => ({ ...round, matches: round.matches.filter(match => (!matchParticipant.value || match.team_ids.includes(matchParticipant.value)) && (matchScope.value !== 'mine' || match.team_ids.some(id => id === sharedTeamId.value || teamsByGame.value.some(team => team.team_id === id && team.captain_user_id === sessionStore.nickname)))) })).filter(round => round.matches.length));
watch([matchScope, matchParticipant], ([scope, participant]) => {
  view.value = 'rounds';
  void router.replace({ path: route.path, query: matchQuery(route.query, scope, participant), hash: route.hash });
});
const selectedTeamId = ref('');
const competitionRuns = ref<CompetitionRunItemDto[]>([]);
const inspectedRunId = ref('');
const inspectedRun = computed(() => competitionRuns.value.find(run => run.run_id === inspectedRunId.value));
const inspectedScore = computed(() => {
  const run = inspectedRun.value;
  if (!run) return null;
  const match = seriesMatches.value.find(item => item.run_ids_by_team[run.team_id] === run.run_id);
  return match ? competitionMatchScores(match, competitionRuns.value)[run.team_id] ?? null : null;
});
const antiplagWarnings = ref<AntiplagiarismWarningDto[]>([]);
const includeBots = ref(false);
const botIds = ref(new Set<string>());
const comparisons = computed(() => splitComparisons(antiplagWarnings.value, botIds.value));
const visibleComparisons = computed(() => includeBots.value
  ? [...comparisons.value.students, ...comparisons.value.bots]
  : comparisons.value.students);
const percent = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 2 });
const antiplagThreshold = ref(0.85);
const isLoading = ref(false);
const isCreatingTeam = ref(false);
const isStarting = ref(false);
const isAdvancing = ref(false);
const isChangingStatus = ref(false);
const isCheckingAntiplag = ref(false);
const isSavingDraftSettings = ref(false);
const moderationBusyTeamId = ref<string | null>(null);
const unregisteringTeamId = ref<string | null>(null);
const errorMessage = ref('');
const competitionLiveMode = ref<'idle' | 'sse' | 'polling'>('idle');
const draftTitle = ref('');
const draftTieBreakPolicy = ref<TieBreakPolicy>('manual');
const draftCodePolicy = ref<CompetitionCodePolicy>('locked_on_start');
const draftPresentationMode = ref<CompetitionPresentationMode>('instant');
const draftMatchSize = ref(2);
const draftAdvancementTopK = ref(1);
let competitionEventSource: EventSource | null = null;
let competitionPollingHandle: ReturnType<typeof setInterval> | null = null;
let antiplagRunSignature = '';
let isRefreshingCompetition = false;
let pendingCompetitionRefresh = false;
let pendingCompetitionReload = false;

const canModerate = computed(() => sessionStore.role === 'teacher' || sessionStore.role === 'admin');
const isBracketPrimaryCompatible = computed(() => {
  if (!competition.value) return false;
  return (
    competition.value.format === 'single_elimination' &&
    competition.value.match_size === 2 &&
    competition.value.advancement_top_k === 1
  );
});
const competitionMatchBoundsLabel = computed(() => {
  if (!competition.value) return 'матч';
  const min = competition.value.min_match_size;
  const max = competition.value.match_size;
  return min === max ? `${max} ${countWord(max, 'игрок', 'игрока', 'игроков')}` : `${min}–${max} игроков`;
});

const canRegister = computed(() => {
  if (!competition.value || !selectedTeamId.value) return false;
  if (!canModerate.value) return false;
  if (competition.value.status !== 'draft') return false;
  return !competition.value.entrants.some((entrant) => entrant.team_id === selectedTeamId.value);
});
const canStart = computed(() => {
  if (!competition.value) return false;
  if (!canModerate.value) return false;
  if (competition.value.status !== 'draft' && competition.value.status !== 'paused') return false;
  const ready = competition.value.entrants.filter((entrant) => entrant.ready && !entrant.banned);
  return ready.length >= 2;
});
const canPause = computed(() => canModerate.value && competition.value?.status === 'running' && !isChangingStatus.value);
const canAdvance = computed(() => canModerate.value && !competition.value?.broadcast && competition.value?.status === 'running' && competition.value.rounds.find(r => r.round_index === competition.value?.current_round_index)?.status === 'finished' && !isAdvancing.value);
const canFinish = computed(
  () =>
    canModerate.value &&
    competition.value?.status === 'completed' && !competition.value.broadcast &&
    (!competition.value.hosted_show || ['podium', 'final'].includes(competition.value.hosted_show.phase)) &&
    !isChangingStatus.value
);
const canSaveDraftSettings = computed(() => {
  if (!competition.value || !canModerate.value) return false;
  if (competition.value.status !== 'draft') return false;
  const titleOk = draftTitle.value.trim().length >= 2;
  const matchSizeOk =
    Number.isFinite(draftMatchSize.value) &&
    draftMatchSize.value >= (competition.value.min_match_size ?? 2) &&
    draftMatchSize.value <= 64;
  const topKOk =
    Number.isFinite(draftAdvancementTopK.value) &&
    draftAdvancementTopK.value >= 1 &&
    draftAdvancementTopK.value <= 64 &&
    draftAdvancementTopK.value <= draftMatchSize.value;
  return titleOk && matchSizeOk && topKOk;
});
const competitionProgressLabel = computed(() => {
  const c = competition.value;
  if (!c || !c.rounds.length) return 'Ожидание первого раунда';
  const round = c.rounds.find(r => r.round_index === c.current_round_index) || c.rounds[c.rounds.length - 1];
  const progress = 'Завершено матчей ' + round.matches.filter(isResolvedCompetitionMatch).length + ' из ' + round.matches.length;
  return isSeries.value ? progress : 'Раунд ' + round.round_index + ' · ' + progress;
});
const readyEntrantsCount = computed(() => competition.value?.entrants.filter((entrant) => entrant.ready && !entrant.banned).length ?? 0);
const bannedEntrantsCount = computed(() => competition.value?.entrants.filter((entrant) => entrant.banned).length ?? 0);
const competitionLeaderboard = computed<CompetitionTeamStatRow[]>(() => {
  const rows: Record<string, CompetitionTeamStatRow> = {};
  const winnerSet = new Set(competition.value?.winner_team_ids ?? []);
  const ensureRow = (teamId: string) => {
    rows[teamId] ??= {
      team_id: teamId,
      name: teamName(teamId),
      wins: 0,
      losses: 0,
      draws: 0,
      points: 0,
    };
    return rows[teamId];
  };

  for (const entrant of competition.value?.entrants ?? []) ensureRow(entrant.team_id);
  for (const round of competition.value?.rounds ?? []) {
    for (const match of round.matches) {
      for (const teamId of match.team_ids) {
        const row = ensureRow(teamId);
        row.points += match.scores_by_team[teamId] ?? 0;
        if (!isResolvedCompetitionMatch(match)) continue;
        const tied = match.team_ids.length > 1 && new Set(match.team_ids.map(id => `${match.placements_by_team[id]}:${match.scores_by_team[id]}`)).size === 1;
        if (tied) row.draws += 1;
        else if (match.advanced_team_ids.includes(teamId)) row.wins += 1;
        else row.losses += 1;
      }
    }
  }

  return Object.values(rows).sort((left, right) => {
    const rightWinner = winnerSet.has(right.team_id) ? 1 : 0;
    const leftWinner = winnerSet.has(left.team_id) ? 1 : 0;
    if (rightWinner !== leftWinner) return rightWinner - leftWinner;
    if (right.wins !== left.wins) return right.wins - left.wins;
    if (right.points !== left.points) return right.points - left.points;
    if (left.losses !== right.losses) return left.losses - right.losses;
    return left.name.localeCompare(right.name);
  });
});
const competitionStatusLabel = computed(() => {
  const status = competition.value?.status;
  if (competition.value?.hosted_show && status !== 'finished') return showStatus(competition.value.hosted_show);
  if (status === 'draft') return 'черновик';
  if (status === 'running') return 'идёт';
  if (status === 'paused') return 'пауза';
  if (status === 'completed') return 'матчи сыграны';
  if (status === 'finished') return 'завершено';
  return 'не загружено';
});
const competitionStatusToneClass = computed(() => {
  return statusPillClass(competition.value?.status ?? 'draft');
});
const competitionLiveLabel = computed(() => {
  if (competitionLiveMode.value === 'sse') return 'обновляется в реальном времени';
  if (competitionLiveMode.value === 'polling') return 'обновляется периодически';
  return 'ожидает обновления';
});
function competitionMatchIsDraw(match: CompetitionMatchDto): boolean {
  return isMatchDraw(gameSlug.value, match.team_ids, competitionMatchScores(match, competitionRuns.value));
}

function teamName(teamId: string): string {
  const found = teamsByGame.value.find((item) => item.team_id === teamId);
  return competition.value?.participant_names?.[teamId] ?? found?.name ?? teamId;
}

function leaderboardPlace(index: number): number {
  const rows = competitionLeaderboard.value;
  const row = rows[index];
  if (!row) return index + 1;
  const winners = competition.value?.winner_team_ids ?? [];
  return rows.findIndex(other =>
    winners.includes(other.team_id) === winners.includes(row.team_id) &&
    other.wins === row.wins && other.points === row.points && other.losses === row.losses
  ) + 1;
}

function scoreLabel(value: number): string {
  return value.toLocaleString('ru-RU', { maximumFractionDigits: 1 });
}

function isResolvedCompetitionMatch(match: CompetitionMatchDto): boolean {
  return match.status === 'finished' || match.status === 'auto_advanced' || match.advanced_team_ids.length > 0;
}

function entrantStatusLabel(entrant: CompetitionEntrantDto): string {
  if (entrant.banned) return 'заблокирован';
  if (entrant.ready) return 'готов';
  return 'готовится';
}

function entrantStatusToneClass(entrant: CompetitionEntrantDto): string {
  if (entrant.banned) return 'agp-pill--danger';
  if (entrant.ready) return 'agp-pill--success';
  return 'agp-pill--warning';
}

function roundStatusLabel(status: CompetitionRoundStatus): string {
  if (status === 'running') return 'идёт';
  if (status === 'finished') return 'завершён';
  return status;
}

function matchStatusLabel(match: CompetitionMatchDto): string {
  const { status } = match;
  const show = competition.value?.hosted_show;
  if (show && status === 'running') {
    return show.match_id === match.match_id ? showStatus(show) : 'Ожидает показа';
  }
  if (status === 'awaiting_tiebreak' && match.tie_break_reason?.startsWith('Сбой')) return 'Нужен повтор';
  if (status === 'pending') return 'ожидает';
  if (status === 'running') return 'идёт';
  if (status === 'finished') return 'завершён';
  if (status === 'awaiting_tiebreak') return 'ничья';
  if (status === 'auto_advanced') return 'без матча';
  return status;
}

function matchNumber(match: CompetitionMatchDto): number {
  const round = competition.value?.rounds.find(round => round.round_index === match.round_index);
  return (round?.matches.findIndex(item => item.match_id === match.match_id) ?? 0) + 1;
}

function runStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    created: 'Создан',
    queued: 'В очереди',
    running: 'Выполняется',
    finished: 'Завершен',
    failed: 'Ошибка',
    timeout: 'Таймаут',
    canceled: 'Остановлен',
  };
  return labels[status] ?? status;
}

function competitionCodePolicyLabel(policy: CompetitionCodePolicy): string {
  if (policy === 'locked_on_registration') return 'с регистрации';
  if (policy === 'allowed_between_matches') return 'между матчами';
  return 'со старта';
}

function syncSelectedTeam(): void {
  if (!selectedTeamId.value && teamsByGame.value[0]) {
    selectedTeamId.value = teamsByGame.value[0].team_id;
    return;
  }
  if (selectedTeamId.value && !teamsByGame.value.some((item) => item.team_id === selectedTeamId.value)) {
    selectedTeamId.value = teamsByGame.value[0]?.team_id ?? '';
  }
}

function syncDraftSettingsFromCompetition(): void {
  if (!competition.value) return;
  draftTitle.value = competition.value.title;
  draftTieBreakPolicy.value = competition.value.tie_break_policy;
  draftCodePolicy.value = competition.value.code_policy;
  draftPresentationMode.value = competition.value.presentation_mode ?? 'instant';
  draftMatchSize.value = competition.value.match_size;
  draftAdvancementTopK.value = competition.value.advancement_top_k;
}

async function ensureCompetitionLoaded(): Promise<void> {
  const competitionIdFromRoute = String(route.params.competitionId || '').trim();
  if (!competitionIdFromRoute) {
    errorMessage.value = 'Не найдено соревнование для просмотра';
    return;
  }

  isLoading.value = true;
  errorMessage.value = '';
  try {
    if (competitionIdFromRoute === 'demo-comp') {
      errorMessage.value = 'Соревнование создается и запускается из лобби.';
      return;
    }
    competition.value = await getCompetition(competitionIdFromRoute);
    gameSlug.value = (await getGame(competition.value.game_id)).slug;
    syncDraftSettingsFromCompetition();
    await refreshCompetitionRelatedData({ reloadCompetition: false });
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось загрузить соревнование';
  } finally {
    isLoading.value = false;
  }
}

async function refreshCompetitionRelatedData(options: { reloadCompetition?: boolean } = {}): Promise<void> {
  if (!competition.value) return;
  const reloadCompetition = options.reloadCompetition !== false;
  if (isRefreshingCompetition) {
    pendingCompetitionRefresh = true;
    pendingCompetitionReload = pendingCompetitionReload || reloadCompetition;
    return;
  }
  let shouldReloadCompetition = reloadCompetition;
  isRefreshingCompetition = true;
  try {
    do {
      pendingCompetitionRefresh = false;
      shouldReloadCompetition = shouldReloadCompetition || pendingCompetitionReload;
      pendingCompetitionReload = false;
      if (!competition.value) return;
      const competitionId: string = competition.value.competition_id;
      const nextCompetition: CompetitionDto = shouldReloadCompetition ? await getCompetition(competitionId) : competition.value;
      shouldReloadCompetition = false;
      if (competition.value?.competition_id !== competitionId) return;
      competition.value = nextCompetition;
      syncDraftSettingsFromCompetition();
      if (nextCompetition.format === 'balanced_series' && nextCompetition.lobby_id) {
        const lobby = await getLobby(nextCompetition.lobby_id);
        sharedTeamId.value = lobby.my_team_id;
        botIds.value = new Set(lobby.teams.filter(team => team.is_bot).map(team => team.team_id));
      } else {
        sharedTeamId.value = null;
        teamsByGame.value = await listTeamsByGame(nextCompetition.game_id);
        botIds.value = new Set(teamsByGame.value.filter(team => team.captain_user_id.startsWith('bot:')).map(team => team.team_id));
      }
      if (competition.value?.competition_id !== competitionId) return;
      competitionRuns.value = await listCompetitionRuns(nextCompetition.competition_id);
      if (competition.value?.competition_id !== competitionId) return;
      syncSelectedTeam();
      await refreshAntiplagiarismWarnings({ silent: true });
    } while (pendingCompetitionRefresh);
  } finally {
    isRefreshingCompetition = false;
  }
}

let inspectorTrigger: HTMLElement | null = null;
async function inspectRunReplay(runId: string, event: Event) {
  inspectorTrigger = event.currentTarget as HTMLElement;
  inspectedRunId.value = runId;
  await nextTick();
  const panel = document.getElementById('competition-inspector');
  panel?.focus({ preventScroll: true });
  panel?.scrollIntoView({ block: 'nearest' });
}
function closeInspector() {
  inspectedRunId.value = '';
  inspectorTrigger?.focus();
  inspectorTrigger = null;
}

function startCompetitionLiveUpdates(competitionId: string): void {
  stopCompetitionLiveUpdates();
  if (typeof EventSource === 'undefined') {
    startCompetitionPolling(competitionId);
    return;
  }
  competitionLiveMode.value = 'sse';

  const applyCompetitionSnapshot = async (payload: CompetitionDto | null): Promise<void> => {
    if (!payload) return;
    competition.value = payload;
    syncDraftSettingsFromCompetition();
    await refreshCompetitionRelatedData({ reloadCompetition: false });
  };

  const onTerminal = (): void => {
    stopCompetitionLiveUpdates();
  };

  const sse = createResilientSSE({
    url: `/api/v1/competitions/${encodeURIComponent(competitionId)}/stream?poll_interval_ms=1000&session_id=${encodeURIComponent(sessionStore.sessionId)}`,
    onOpen(source) {
      source.addEventListener('agp.update', (event: MessageEvent) => {
        try {
          const envelope = JSON.parse(event.data) as StreamEnvelopeDto<CompetitionDto>;
          if (envelope.channel !== 'competition') return;
          void applyCompetitionSnapshot(envelope.payload ?? null);
        } catch {
          // ignore malformed stream payload
        }
      });

      source.addEventListener('competition', (event: MessageEvent) => {
        try {
          void applyCompetitionSnapshot(JSON.parse(event.data) as CompetitionDto);
        } catch {
          // ignore malformed legacy payload
        }
      });

      source.addEventListener('agp.terminal', onTerminal);
      source.addEventListener('terminal', onTerminal);
    },
    onFallbackToPolling() {
      if (competition.value?.status === 'finished') {
        stopCompetitionLiveUpdates();
        return;
      }
      startCompetitionPolling(competitionId);
    },
  });
  competitionEventSource = sse as unknown as EventSource;
}

function startCompetitionPolling(competitionId: string): void {
  stopCompetitionPolling();
  competitionLiveMode.value = 'polling';
  competitionPollingHandle = setInterval(async () => {
    if (document.hidden) return;
    try {
      if (!competition.value || competition.value.competition_id !== competitionId) {
        competition.value = await getCompetition(competitionId);
      }
      await refreshCompetitionRelatedData();
      if (competition.value?.status === 'finished') {
        stopCompetitionLiveUpdates();
      }
    } catch {
      // transient polling failures are ignored
    }
  }, 2000);
}

function stopCompetitionPolling(): void {
  if (!competitionPollingHandle) return;
  clearInterval(competitionPollingHandle);
  competitionPollingHandle = null;
}

function stopCompetitionEventStream(): void {
  if (!competitionEventSource) return;
  (competitionEventSource as unknown as { close: () => void }).close();
  competitionEventSource = null;
}

function stopCompetitionLiveUpdates(): void {
  stopCompetitionEventStream();
  stopCompetitionPolling();
  competitionLiveMode.value = 'idle';
}

async function createTeamForCompetitionGame(): Promise<void> {
  if (!competition.value) return;
  isCreatingTeam.value = true;
  errorMessage.value = '';
  try {
    const created = await createTeam({
      game_id: competition.value.game_id,
      name: `Игрок ${sessionStore.nickname}`,
      captain_user_id: sessionStore.nickname,
    });
    await refreshCompetitionRelatedData();
    selectedTeamId.value = created.team_id;
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось создать игрока';
  } finally {
    isCreatingTeam.value = false;
  }
}

function resetDraftSettings(): void {
  syncDraftSettingsFromCompetition();
}

async function saveDraftSettings(): Promise<void> {
  if (!competition.value || !canModerate.value || competition.value.status !== 'draft') return;
  if (!canSaveDraftSettings.value) return;
  isSavingDraftSettings.value = true;
  errorMessage.value = '';
  try {
    competition.value = await patchCompetition({
      competition_id: competition.value.competition_id,
      title: draftTitle.value,
      tie_break_policy: draftTieBreakPolicy.value,
      code_policy: draftCodePolicy.value,
      presentation_mode: draftPresentationMode.value,
      match_size: draftMatchSize.value,
      advancement_top_k: draftAdvancementTopK.value,
    });
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось сохранить настройки соревнования';
  } finally {
    isSavingDraftSettings.value = false;
  }
}

async function registerSelectedTeam(): Promise<void> {
  if (!competition.value || !selectedTeamId.value || !canModerate.value) return;
  errorMessage.value = '';
  try {
    competition.value = await registerCompetitionTeam({
      competition_id: competition.value.competition_id,
      team_id: selectedTeamId.value,
    });
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось зарегистрировать игрока';
  }
}

async function unregisterEntrant(teamId: string): Promise<void> {
  if (!competition.value || !canModerate.value) return;
  unregisteringTeamId.value = teamId;
  errorMessage.value = '';
  try {
    competition.value = await unregisterCompetitionTeam({
      competition_id: competition.value.competition_id,
      team_id: teamId,
    });
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось снять игрока с регистрации';
  } finally {
    unregisteringTeamId.value = null;
  }
}

async function setEntrantNotReady(teamId: string): Promise<void> {
  if (!competition.value || !canModerate.value) return;
  moderationBusyTeamId.value = teamId;
  errorMessage.value = '';
  try {
    competition.value = await setCompetitionEntrantNotReady({
      competition_id: competition.value.competition_id,
      team_id: teamId,
      reason: 'готовность снята преподавателем',
    });
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось перевести игрока в статус подготовки';
  } finally {
    moderationBusyTeamId.value = null;
  }
}

async function toggleEntrantBan(teamId: string, banned: boolean): Promise<void> {
  if (!competition.value || !canModerate.value) return;
  moderationBusyTeamId.value = teamId;
  errorMessage.value = '';
  try {
    competition.value = await setCompetitionEntrantBan({
      competition_id: competition.value.competition_id,
      team_id: teamId,
      banned,
      reason: banned ? 'заблокировано преподавателем' : 'ограничение снято преподавателем',
    });
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось изменить бан игрока';
  } finally {
    moderationBusyTeamId.value = null;
  }
}

async function startCurrentCompetition(): Promise<void> {
  if (!competition.value || !canModerate.value) return;
  isStarting.value = true;
  errorMessage.value = '';
  try {
    competition.value = await startCompetition({
      competition_id: competition.value.competition_id,
      requested_by: sessionStore.nickname,
    });
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось запустить соревнование';
  } finally {
    isStarting.value = false;
  }
}

async function advanceCurrentCompetition(): Promise<void> {
  if (!competition.value || !canModerate.value) return;
  isAdvancing.value = true;
  errorMessage.value = '';
  try {
    competition.value = await advanceCompetition({
      competition_id: competition.value.competition_id,
      requested_by: sessionStore.nickname,
    });
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось продвинуть соревнование';
  } finally {
    isAdvancing.value = false;
  }
}

const tieDialog = ref<CompetitionMatchDto | null>(null);
const tieSelected = ref<string[]>([]);
const tieError = ref('');
const tieSingle = computed({
  get: () => tieSelected.value[0],
  set: (id: string) => { tieSelected.value = [id]; },
});
const tieLimit = computed(() => Math.min(competition.value?.advancement_top_k ?? 1, tieDialog.value?.team_ids.length ?? 0));
const tieScores = computed(() => tieDialog.value ? competitionMatchScores(tieDialog.value, competitionRuns.value) : {});
function openTieDialog(match: CompetitionMatchDto) {
  tieError.value = '';
  tieDialog.value = match;
  tieSelected.value = leadingTeams(match, tieLimit.value);
}
watch(seriesMatches, matches => {
  if (tieDialog.value && !matches.some(match => match.match_id === tieDialog.value?.match_id && requiresTieDecision(match))) {
    tieDialog.value = null;
  }
});
async function applyTieDecision(): Promise<void> {
  const match = tieDialog.value;
  if (!competition.value || !match || tieSelected.value.length !== tieLimit.value || isAdvancing.value) return;
  isAdvancing.value = true;
  try {
    competition.value = await resolveCompetitionMatchTie({
      competition_id: competition.value.competition_id,
      round_index: match.round_index,
      match_id: match.match_id,
      advanced_team_ids: tieSelected.value,
    });
    tieDialog.value = null;
    await refreshCompetitionRelatedData();
  } catch (e) {
    const message = e instanceof Error ? e.message : 'Не удалось применить решение';
    if (tieDialog.value) tieError.value = message;
    else errorMessage.value = message;
  } finally { isAdvancing.value = false; }
}
async function retryMatch(matchId: string): Promise<void> {
  if (!competition.value || isAdvancing.value) return;
  isAdvancing.value = true;
  try { competition.value = await retryCompetitionMatch(competition.value.competition_id, matchId); await refreshCompetitionRelatedData(); }
  catch (e) { errorMessage.value = e instanceof Error ? e.message : 'Не удалось повторить матч'; }
  finally { isAdvancing.value = false; }
}

async function pauseCurrentCompetition(): Promise<void> {
  if (!competition.value || !canModerate.value) return;
  isChangingStatus.value = true;
  errorMessage.value = '';
  try {
    competition.value = await pauseCompetition(competition.value.competition_id);
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось поставить соревнование на паузу';
  } finally {
    isChangingStatus.value = false;
  }
}

async function finishCurrentCompetition(): Promise<void> {
  if (!competition.value || !canModerate.value) return;
  isChangingStatus.value = true;
  errorMessage.value = '';
  try {
    competition.value = await finishCompetition(competition.value.competition_id);
    await refreshCompetitionRelatedData();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось завершить соревнование';
  } finally {
    isChangingStatus.value = false;
  }
}

function currentAntiplagiarismSignature(): string {
  return [
    antiplagThreshold.value,
    ...competitionRuns.value
      .map((run) => `${run.run_id}:${run.team_id}:${run.status}`)
      .sort((left, right) => left.localeCompare(right)),
  ].join('|');
}

async function refreshAntiplagiarismWarnings(options: { force?: boolean; silent?: boolean } = {}): Promise<void> {
  if (!competition.value || !canModerate.value) return;
  const signature = currentAntiplagiarismSignature();
  if (!options.force && signature === antiplagRunSignature) return;
  if (!options.silent) {
    isCheckingAntiplag.value = true;
    errorMessage.value = '';
  }
  try {
    antiplagWarnings.value = await checkCompetitionAntiplagiarism({
      competition_id: competition.value.competition_id,
      similarity_threshold: antiplagThreshold.value,
      min_token_count: 12,
    });
    antiplagRunSignature = signature;
  } catch (error) {
    if (!options.silent) {
      errorMessage.value = error instanceof Error ? error.message : 'Не удалось выполнить проверку схожести';
    }
  } finally {
    if (!options.silent) {
      isCheckingAntiplag.value = false;
    }
  }
}

async function runAntiplagiarismCheck(): Promise<void> {
  await refreshAntiplagiarismWarnings({ force: true });
}

onMounted(async () => {
  const path = route.fullPath;
  const top = takeMatchPosition(path);
  await ensureCompetitionLoaded();
  if (competition.value && route.fullPath === path) {
    if (!competition.value.entrants.some(team => team.team_id === matchParticipant.value)) {
      matchParticipant.value = '';
    }
    startCompetitionLiveUpdates(competition.value.competition_id);
    await nextTick();
    if (top !== undefined) window.scrollTo(0, top);
  }
});

onUnmounted(() => {
  stopCompetitionLiveUpdates();
});

const competitionMenuItems = computed<ActionMenuItem[]>(() => {
  if (!competition.value) return [];
  const items: ActionMenuItem[] = [];
  if (competition.value.status === 'draft') {
    items.push({ id: 'create-player', label: 'Создать игрока', disabled: isCreatingTeam.value });
    items.push({ id: 'register', label: 'Зарегистрировать выбранного игрока', disabled: !canRegister.value });
  }
  if (competition.value.status === 'running' && !competition.value.hosted_show) items.push({ id: 'pause', label: 'Приостановить турнир', disabled: !canPause.value });
  return items;
});
function handleCompetitionMenu(action: string): void {
  if (action === 'create-player') void createTeamForCompetitionGame();
  if (action === 'register') void registerSelectedTeam();
  if (action === 'pause') void pauseCurrentCompetition();
}
function entrantMenu(entrant: CompetitionDto['entrants'][number]): ActionMenuItem[] {
  const busy = moderationBusyTeamId.value === entrant.team_id || unregisteringTeamId.value === entrant.team_id;
  const items: ActionMenuItem[] = [{ id: 'ban', label: entrant.banned ? 'Разрешить участие' : 'Заблокировать участие', danger: !entrant.banned, disabled: busy }];
  if (entrant.ready && !entrant.banned) items.unshift({ id: 'not-ready', label: 'Снять готовность', disabled: busy });
  if (competition.value?.status === 'draft') items.push({ id: 'remove', label: 'Убрать из турнира', danger: true, disabled: busy });
  return items;
}
function handleEntrantMenu(entrant: CompetitionDto['entrants'][number], action: string): void {
  if (action === 'ban') void toggleEntrantBan(entrant.team_id, !entrant.banned);
  if (action === 'not-ready') void setEntrantNotReady(entrant.team_id);
  if (action === 'remove') void unregisterEntrant(entrant.team_id);
}
</script>

<style scoped>


.competition-page {
  gap: 0.75rem;
}

.competition-hero,
.competition-command-center {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  align-items: flex-start;
}

.competition-hero {
  position: relative;
  overflow: hidden;
  background: var(--agp-surface);
  background-position: center, center, center, right 1rem center;
  background-repeat: no-repeat;
}

.competition-hero h1 {
  line-height: 1.15;
}

.competition-hero::before {
  content: none;
}

.competition-hero > * {
  position: relative;
}

.competition-kicker {
  color: var(--agp-primary);
  font-size: 0.74rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.competition-view-toggle {
  flex-shrink: 0;
}

.competition-view-toggle .btn {
  border-radius: 999px;
  font-weight: 700;
}

.competition-view-toggle .btn.active {
  background: var(--agp-action);
  border-color: var(--agp-action);
  color: var(--arena-on-primary);
}

.competition-command-center,
.competition-section-card,
.competition-settings-card,
.competition-leaderboard {
  position: relative;
  overflow: hidden;
}

.competition-command-center {
  background: var(--agp-surface);
  align-items: center;
}

.competition-section-card::before,
.competition-settings-card::before,
.competition-leaderboard::before {
  content: none;
}

.competition-section-card > *,
.competition-settings-card > *,
.competition-leaderboard > * {
  position: relative;
}

.competition-command-main {
  min-width: 0;
  flex: 1 1 auto;
}

.competition-status-line,
.competition-actions > div {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
}

.competition-actions {
  flex: 0 0 auto;
}

.competition-actions summary,
.competition-admin-details > summary {
  cursor: pointer;
  list-style: none;
  user-select: none;
}

.competition-actions summary::-webkit-details-marker,
.competition-admin-details > summary::-webkit-details-marker {
  display: none;
}

.competition-actions summary {
  border: 1px solid var(--agp-border);
  border-radius: 999px;
  background: var(--agp-surface);
  padding: 0.45rem 0.8rem;
  color: var(--agp-text);
  font-weight: 700;
}

.competition-actions[open] summary {
  margin-bottom: 0.65rem;
}

.competition-focus-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(18rem, 24rem);
  gap: 0.75rem;
  align-items: start;
}

.competition-rounds-card {
  grid-column: 1;
  grid-row: 1 / span 3;
}

.competition-participants-card,
.competition-side-card {
  grid-column: 2;
}

.competition-section-title {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  align-items: center;
  margin-bottom: 0.75rem;
}

.competition-entrant-list,
.competition-match-players {
  display: grid;
  gap: 0.5rem;
}

.competition-entrant-row,
.competition-match-player {
  border: 1px solid rgba(148, 163, 184, 0.28);
  border-radius: 0.85rem;
  background: var(--agp-surface);
  padding: 0.65rem;
}

.competition-entrant-row {
  display: grid;
  gap: 0.5rem;
}

.competition-entrant-row > div:first-child,
.competition-match-player > div {
  min-width: 0;
  display: grid;
  gap: 0.12rem;
}

.competition-entrant-row strong,
.competition-match-player strong {
  overflow-wrap: anywhere;
}

.competition-entrant-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}

.competition-match-player {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.competition-match-player span:not(.competition-advanced-badge) {
  color: var(--agp-text-muted);
  font-size: 0.82rem;
}

.competition-match-player.advanced {
  border-color: var(--agp-border);
  background: var(--agp-surface);
}

.competition-advanced-badge {
  border-radius: 999px;
  background: var(--agp-primary-soft);
  color: var(--agp-primary);
  font-size: 0.74rem;
  font-weight: 700;
  padding: 0.2rem 0.55rem;
}

.competition-stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.5rem;
}

.competition-stat {
  position: relative;
  overflow: hidden;
  border: 1px solid rgba(148, 163, 184, 0.24);
  border-radius: 1rem;
  background: var(--agp-surface);
  padding: 0.75rem;
}

.competition-stat span {
  display: block;
  color: var(--agp-text-muted);
  font-size: 0.74rem;
  font-weight: 700;
  letter-spacing: 0.03em;
  text-transform: uppercase;
}

.competition-stat strong {
  display: block;
  margin-top: 0.15rem;
  overflow-wrap: anywhere;
}

.competition-warning {
  border: 1px solid rgba(217, 119, 6, 0.26);
  border-radius: 0.9rem;
  background: var(--arena-warning-soft);
  color: var(--agp-warning);
  padding: 0.65rem 0.8rem;
}

.competition-leaderboard {
  display: grid;
  gap: 0.75rem;
}

.competition-leaderboard-head {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  align-items: flex-start;
}

.competition-winner-callout {
  border: 1px solid rgba(20, 184, 166, 0.24);
  border-radius: 0.65rem;
  background: var(--agp-primary-soft);
  padding: 0.45rem 0.65rem;
  display: grid;
  gap: 0.05rem;
  min-width: 12rem;
}

.competition-winner-callout span {
  color: var(--agp-text-muted);
  font-size: 0.74rem;
  font-weight: 700;
  text-transform: uppercase;
}

.competition-leaderboard-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
  gap: 0.5rem;
}

.competition-side-card .competition-leaderboard-list {
  grid-template-columns: 1fr;
}

.competition-leaderboard-row {
  border: 1px solid var(--agp-border);
  border-radius: 0.75rem;
  background: var(--agp-surface);
  padding: 0.55rem 0.65rem;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.5rem;
  align-items: center;
}

.competition-leaderboard-row.winner {
  border-color: var(--agp-border);
  background: var(--agp-surface);
}

.competition-leaderboard-row > div {
  display: grid;
  gap: 0.05rem;
  min-width: 0;
}

.competition-leaderboard-row span:not(.competition-leaderboard-place) {
  color: var(--agp-text-muted);
  font-size: 0.8rem;
}

.competition-leaderboard-place {
  width: 1.65rem;
  height: 1.65rem;
  border-radius: 999px;
  display: grid;
  place-items: center;
  background: var(--agp-primary-soft);
  color: var(--agp-primary);
  font-weight: 700;
  font-size: 0.78rem;
}

.competition-table {
  --bs-table-bg: transparent;
  --bs-table-striped-bg: rgba(248, 250, 252, 0.82);
  border-color: var(--agp-border);
}

.competition-table thead th {
  color: var(--agp-text-muted);
  font-size: 0.74rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.competition-table--compact {
  font-size: 0.86rem;
}

.competition-match-card,
.competition-bracket-node,
.competition-bracket-node-inner {
  border: 1px solid rgba(148, 163, 184, 0.32);
  border-radius: 0.85rem;
  background: var(--agp-surface);
}

.competition-match-card {
  padding: 0.85rem;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.05);
}

.competition-admin-details {
  background: var(--agp-surface);
}

.competition-admin-details > summary {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  align-items: center;
  font-weight: 700;
}

.competition-admin-details > summary small {
  color: var(--agp-text-muted);
  font-weight: 700;
}

.competition-admin-details[open] > summary {
  margin-bottom: 0.9rem;
}

.bot-filter { display: inline-flex; gap: .45rem; align-items: center; min-height: 40px; cursor: pointer; }
.bot-filter input { accent-color: var(--agp-primary); }
.competition-admin-subsection {
  overflow-x: auto;
  border-top: 1px solid rgba(148, 163, 184, 0.22);
  padding-top: 0.85rem;
  margin-top: 0.85rem;
}

.competition-admin-subsection:first-of-type {
  border-top: 0;
  padding-top: 0;
  margin-top: 0;
}

.competition-bracket-round {
  min-width: 18rem;
  border: 1px solid rgba(148, 163, 184, 0.28);
  border-radius: 1rem;
  background: var(--agp-surface);
}

.competition-bracket-node {
  padding: 0.65rem;
}

.competition-bracket-node-inner {
  padding: 0.65rem;
  margin-bottom: 0.5rem;
}

@media (max-width: 1080px) {
  .competition-hero,
  .competition-command-center {
    flex-direction: column;
  }

  .competition-actions {
    flex-basis: auto;
    width: 100%;
  }

  .competition-focus-layout {
    grid-template-columns: 1fr;
  }

  .competition-rounds-card,
  .competition-participants-card,
  .competition-side-card {
    grid-column: auto;
    grid-row: auto;
  }

  .competition-rounds-card {
    order: 1;
  }

  .competition-side-card {
    order: 2;
  }

  .competition-participants-card {
    order: 3;
  }
}

@media (max-width: 720px) {
  .competition-stat-grid {
    grid-template-columns: 1fr 1fr;
  }

  .competition-view-toggle {
    width: 100%;
  }

  .competition-view-toggle .btn {
    flex: 1 1 0;
  }
}

@media (max-width: 520px) {
  .competition-stat-grid,
  .competition-leaderboard-list {
    grid-template-columns: 1fr;
  }
}

.arena-tournament-filters{display:flex;gap:12px}.arena-tournament-filters label{min-width:180px}.competition-stat-grid{margin-top:12px!important}.competition-stat{padding:8px 12px}.arena-next-round{align-self:center}@media(max-width:600px){.arena-tournament-filters label{min-width:0;flex:1}}
.arena-modal-backdrop{position:fixed;inset:0;background:#10182766;z-index:300;display:grid;place-items:center;padding:16px}.arena-tie-dialog{padding:24px;width:min(420px,100%);display:grid;gap:12px;max-height:85dvh;overflow:auto}.arena-tie-dialog label{display:flex;align-items:center;gap:8px;min-height:36px}.arena-tie-dialog footer{display:flex;justify-content:flex-end;gap:8px;margin-top:8px}

.competition-focus-layout--matches{grid-template-columns:minmax(0,1fr)}.competition-focus-layout--matches .competition-rounds-card{grid-column:1;grid-row:auto}.competition-focus-layout:not(.competition-focus-layout--matches) .competition-participants-card,.competition-focus-layout:not(.competition-focus-layout--matches) .competition-leaderboard-card{grid-column:auto;grid-row:auto}.competition-actions summary{background:var(--agp-surface);border-radius:6px}
.competition-view-toggle .btn{border-radius:6px}.competition-view-toggle .btn.active{color:var(--arena-on-primary)}.competition-stat{border-radius:8px;background:var(--agp-surface-soft);border-color:var(--agp-border)}.competition-stat-grid{gap:8px}.competition-hero{padding:16px!important}.competition-match-card{border-radius:8px;box-shadow:none;background:var(--agp-surface);border-color:var(--agp-border)}.competition-rounds-card>div>article{background:var(--agp-surface-soft);border-radius:8px}

.competition-page-heading h1 { margin: 8px 0 4px; font-size: 24px; line-height: 32px; font-weight: 600; }
.competition-page-heading p { font-size: 13px; }
.competition-command-center { gap: 12px; }
.competition-progress { margin-top: 8px; font-size: 13px; color: var(--agp-text-muted); }
.competition-tabs { display: flex; gap: 24px; align-items: center; border-bottom: 1px solid var(--agp-border); }
.competition-tabs button, .competition-tabs a { border: 0; border-radius: 0; background: none; padding: 12px 0; min-height: 44px; color: var(--agp-text-muted); font-size: 13px; text-decoration: none; border-bottom: 2px solid transparent; }
.competition-tabs .active { border-bottom-color: var(--agp-primary); color: var(--agp-primary); font-weight: 600; }
.competition-focus-layout--table { grid-template-columns: minmax(0,1fr); }
.competition-results-table { grid-column: 1; overflow-x: auto; }
.competition-result-winner > td { background: var(--arena-success-soft); }
.competition-result-winner td:nth-child(2) { font-weight: 600; }
@media(max-width:600px) { .competition-command-center { flex-wrap: wrap; } .competition-command-main { flex-basis: 100%; } .competition-tabs { gap: 20px; } }

.competition-page-heading h1 { overflow-wrap: anywhere; }
.competition-command-main { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem 1rem; }
.competition-command-main .competition-progress { margin: 0; }
.competition-command-main .competition-warning { flex-basis: 100%; }
.cup-winners { display: flex; align-items: center; gap: .4rem; flex-wrap: wrap; margin-right: auto; }
.cup-winners > svg { color: var(--agp-success); width: 1.4rem; height: 1.4rem; }
.cup-winners > span { font-size: .9rem; color: var(--agp-text-muted); }
.cup-winners strong { display: inline-flex; gap: .45rem; align-items: center; font-size: 1.15rem; overflow-wrap: anywhere; }
.cup-winners .team-crest { width: 1.8rem; }
.series-preview { padding: .8rem 1rem; }
.series-preview[open] summary { margin-bottom: .8rem; }
.series-preview summary { font-weight: 600; cursor: pointer; }
.series-grid .upcoming-match { border-color: var(--agp-primary); background: var(--agp-primary-soft); }
.competition-bracket-node.winner-path { border-color: var(--agp-success); border-left-width: 4px; }
.arena-tie-dialog label { min-height: 44px; cursor: pointer; overflow-wrap: anywhere; }
.arena-tie-dialog label:has(input:checked) { background: var(--agp-primary-soft); }
.arena-tie-dialog label:has(input:disabled) { color: var(--agp-text-muted); cursor: default; }
.arena-tie-dialog input { accent-color: var(--agp-primary); margin-left: .4rem; }
.series-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .8rem; }
.series-page .competition-rounds-card .series-round { background: transparent; }
.series-grid .competition-match-card { margin: 0; }
@media (max-width: 1080px) {
  .competition-command-center { align-items: stretch; }
  .competition-command-main { width: 100%; }
}
@media (max-width: 820px) {
  .series-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 600px) {
  .cup-winners { flex-basis: 100%; }
  .series-grid .competition-match-card { padding: .7rem; }
}
</style>
