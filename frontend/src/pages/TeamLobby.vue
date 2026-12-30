<template>
  <DeletedLobbyNotice v-if="deleted" :title="lobby.title" :code="(tab === 'code' || dirty) && me?.character ? code : ''" />
  <section v-else class="team-room" :class="{ coding: tab === 'code' }">
    <ArenaTutor ref="tutor" v-if="data && !data.locked && me?.slot" :game-id="lobby.game_id" :lobby-id="id"
      :policy="lobby.tutor_mode" :slot="me.character ? me.slot : 'rules'" :character="me.character" :code="me.character ? code : ''"
      :outside-editor="tab !== 'code' || previewing" :selection="tutorEditor?.selectedLines" @line="showTutorLine" />
    <LobbyHero ref="hero" :title="lobby.title" :slug="gameSlug" :compact="tab === 'code' || tab === 'rules' || viewingCode">
      {{ gameTitle }} · {{ occupied }} {{ countWord(occupied, 'команда', 'команды', 'команд') }} из
      {{ lobby.max_teams }} · {{ data?.captain_fills_vacancies && data.size > 1 ? 'от 1 до ' + data.size + ' игроков в команде' : data?.size + ' чел. в команде' }}
      <template v-if="data" #actions>
        <div class="room-actions">
          <div class="room-status"><strong class="room-mode">{{ mode }}</strong></div>
          <RouterLink v-if="own" class="own-team" :to="{ path: route.path, query: { team: own.id } }"
            :aria-label="'Открыть команду «' + own.name + '»'">
            <TeamCrest v-if="own.crest" :symbol="own.crest" />
            <AppIcon v-else name="users" />
            <span><small>Команда{{ own.training_only ? ' · вне зачёта' : '' }}</small>{{ own.name }}</span>
            <AppIcon name="next" />
          </RouterLink>
          <span v-if="data.locked">Составы зафиксированы</span>
          <button
            v-else-if="captain && own"
            type="button"
            class="btn room-action" :class="{ 'ready-action': published && own.ready && !own.queued }"
            :disabled="busy || !own.ready"
            :aria-describedby="!own.ready && showSeatProgress ? 'seat-count' : undefined"
            @click="act(own.queued ? 'stop' : 'queue')"
          >
            {{ own.queued ? 'Покинуть очередь' : 'В очередь' }}
          </button>
          <small v-if="captain && own && !own.ready && !data.locked && !showSeatProgress" class="queue-requirement">
            Для очереди нужны все программы · {{ publishedCount }}/{{ data.size }}
          </small>
          <LobbyManagementMenu
            v-if="data.staff"
            :lobby="lobby"
            :tournament-active="Boolean(active)"
            :player-actions="roleActions"
            @player="$event === 'join' ? join() : act('observe')"
            :busy="busy"
            @saved="settingsSaved"
            @copied="note = 'Ссылка на лобби скопирована.'"
            @status="changeStatus"
            @delete="removeLobby"
          />
        </div>
      </template>
    </LobbyHero>
    <LobbyGuardMonitor v-if="data?.staff && lobby.fair_mode" :lobby="lobby" />
    <p v-else-if="lobby.fair_mode">Честный режим · {{ lobby.guard_room_name }}. Оставайтесь в сети exam.</p>
    <BotDuelDialog
      v-if="botMode && own && data && !data.locked"
      :game="gameSlug" :hero="me?.character ? roleName(me.character) : undefined" :practice="botMode === 'practice'" :training="own.training_only" :busy="busy" :error="error"
      @close="botMode = undefined" @start="duel({ bot_difficulty: $event }, botMode === 'practice')"
    />
    <p v-else-if="error" class="alert alert-danger mb-0" role="alert">{{ error }}</p>
    <p v-else-if="refreshError" class="alert alert-warning mb-0" role="status">{{ refreshError }}</p>
    <p v-else-if="note" class="alert alert-success mb-0" role="status">{{ note }}</p>
    <template v-if="data">
      <DraftComparison separate-publication v-if="conflict && comparing && tab === 'code'" :remote="conflict" :local="code"
        :title="roleName(me?.character) + (seatNumber ? ' · место ' + seatNumber : '')"
        :busy="busy" :locked="data.locked" @close="comparing = false"
        @remote="useRemote" @local="keepLocal" />
      <div class="room-navigation" :class="{ 'sticky-teams': tab === 'teams' }">
        <strong v-if="pastHero && tab === 'teams'" class="sticky-title">{{ lobby.title }}</strong>
        <nav class="room-tabs" aria-label="Разделы лобби">
          <RouterLink
            v-for="(label, key) in tabs"
            :key="key"
            :aria-current="tab === key ? 'page' : undefined"
            :to="tabTarget(key)"
          >
            {{ label }}
          </RouterLink>
        </nav>
        <div v-if="showSeatProgress" class="seat-progress">
          <small id="seat-count" role="status">
            <template v-if="captain && !own?.ready && !data.locked">
              <span class="seat-count-extra">Для очереди готово {{ publishedCount }} из {{ data.size }} {{ data.size % 10 === 1 && data.size % 100 !== 11 ? 'программы' : 'программ' }}</span>
              <span class="seat-count-compact">Готово {{ publishedCount }} из {{ data.size }}</span>
            </template>
            <template v-else>Опубликовано {{ publishedCount }} из {{ data.size }}</template>
          </small>
          <button v-if="nextPosition && !data.locked" class="btn btn-sm" :class="published ? 'btn-primary' : 'btn-outline-primary'" :disabled="busy"
            @click="editPosition(nextPosition.slot)">К месту {{ slots.indexOf(nextPosition.slot) + 1 }} →</button>
          <button type="button" class="seat-help" :aria-expanded="showSeatHelp" aria-controls="seat-instructions"
            aria-label="Как заполнять места" title="Как заполнять места" @click="showSeatHelp = !showSeatHelp">
            <AppIcon name="info" />
          </button>
        </div>
      </div>
      <p v-if="showSeatProgress" v-show="showSeatHelp"
        id="seat-instructions" class="mb-0 small text-muted">
        Выберите место, роль и опубликуйте программу.
        <template v-if="hasCovers">Когда место займёт игрок, ему нужно будет опубликовать свой код. Ваш черновик сохранится.</template>
        <template v-else>Черновики сохраняются автоматически. Для командных матчей опубликуйте каждую программу.</template>
      </p>
      <section v-if="!own && member && !data.locked && incoming.length"
        class="agp-card p-3 invitations" :class="{ reading: tab === 'rules' }"
        aria-label="Приглашения в команду" aria-live="polite">
        <div v-for="[key, inv] in incoming" :key="key" class="rowline">
          <strong>Приглашение в команду «{{ teamName(inv.team_id) }}»</strong>
          <div class="actions">
            <button class="btn btn-sm btn-primary" :disabled="busy" @click="act('accept', { target: key })">
              Принять
            </button>
            <button class="btn btn-sm btn-outline-secondary" :disabled="busy" @click="act('decline', { target: key })">
              Отклонить
            </button>
          </div>
        </div>
      </section>
      <CardLink v-if="active" class="agp-card p-3 rowline cup-banner" :to="active.hosted_show ? undefined : '/competitions/' + active.competition_id">
        <div>
          <strong>{{ active.title }}<template v-if="activeMatch"> · {{ activeMatch }}</template></strong>
          <small v-if="own" class="d-block text-muted">
            {{ active.entrants.some(e => e.team_id === own?.id) ? 'Ваша команда в зачёте' : 'Ваша команда вне зачёта этой серии' }}
          </small>
        </div>
        <div v-if="active.hosted_show" class="actions">
          <CompetitionShowLink :competition="active" :staff="data.staff" />
          <RouterLink class="btn btn-outline-secondary" :to="'/competitions/' + active.competition_id">{{
            active.format === 'balanced_series' ? 'Таблица и матчи' : 'Сетка и результаты'
          }}</RouterLink>
        </div>
        <AppIcon v-else name="next" class="text-muted" />
      </CardLink>
      <LineupDesk v-if="active?.lineup_rules && own" :competition="active" />
      <TeamActionDialog
        v-if="teamDialog && targetTeam && !data.locked"
        :action="teamDialog.action"
        :team="targetTeam"
        :teams="data.teams"
        :busy="busy"
        @apply="act"
        @close="teamDialog = null"
      />
      <template v-if="tab === 'teams' && detail">
        <TeamDetails
          :key="detail.id"
          :team="detail"
          :data="data"
          :players="players(detail)"
          :own="own"
          :captain="captain"
          :busy="busy"
          :path="path"
          :status="status(detail)"
          :role-name="roleName"
          :version="versionLabel"
          :current="current"
          :history="history"
          :tournaments="teamTournaments(series, detail.id, own?.id)"
          @action="act"
          :duel-available="canChallenge(detail)"
          :bot-duel-available="detail === own && duelsOpen"
          @bot-duel="openBots('team')"
          @manage="selectTeamAction($event, detail)"
          @preview="viewingCode = $event"
          @duel="duel({ opponent_team_id: detail.id }, false)"
          @edit="editPosition"
        />
      </template>
      <template v-else-if="tab === 'teams'">
        <TeamMatchList
          v-if="current.length"
          heading="Текущие матчи"
          :matches="current"
          :highlight="own?.id"
        />
        <div v-if="own && !data.locked" class="rowline small text-muted">
          <span v-if="own.ready">В очереди {{ queueSize }}.</span>
          <span v-else>
            Опубликовано программ — {{ publishedCount }} из {{ data.size }}.
            <template v-if="canInvite && hasCovers">Пригласите игроков или опубликуйте код за свободные места.</template>
            <template v-else-if="canInvite">Пригласите игроков из списка «Без команды».</template>
            <template v-else>Для матча опубликуйте все программы.</template>
          </span>
          <button v-if="own.ready && duelsOpen" class="btn btn-outline-primary" :disabled="busy" @click="openBots('team')">
            Дуэль с ботами
          </button>
          <RouterLink v-if="needsPublication && !own.training_only" :to="tabTarget('code')">
            {{ member?.character ? 'Открыть редактор' : 'Выбрать роль' }} →
          </RouterLink>
        </div>
        <p v-else-if="!current.length && !active && !data.locked && !incoming.length" class="small text-muted mb-0">
          Сейчас матчей нет · в очереди {{ queueSize }}{{ queueSize === 1 ? ' · нужен соперник' : '' }}
        </p>
        <article v-if="!own && member && !data.locked && (data.staff || occupied < lobby.max_teams || !incoming.length)" class="agp-card p-3 stack">
          <template v-if="data.staff || occupied < lobby.max_teams">
            <h2>
              {{ data.staff ? 'Ваша тренировочная команда' : incoming.length ? 'Или создайте свою команду' : 'Вступление в команду' }}
            </h2>
            <span v-if="data.staff" class="text-muted"
              >Вы пишете программы для всех ролей. Команда не занимает место в лобби и играет только на
              тренировках. Можно также принять приглашение в обычную команду.</span
            >
            <span v-else-if="!incoming.length" class="text-muted small">Попросите капитана пригласить вас по имени или создайте команду.</span>
            <form
              class="team-form"
              @submit.prevent="!crestOwner && name && act(data.staff ? 'create_training' : 'create', { name, crest })"
            >
              <TeamCrestPicker preview :teams="data.teams" :value="crest" :disabled="busy" @select="pickedCrest = $event" />
              <input
                v-model.trim="name"
                class="form-control"
                maxlength="48"
                placeholder="Название команды"
                aria-label="Название команды"
              />
              <button type="submit" class="btn btn-primary" :disabled="busy || !name || !!crestOwner">
                {{ data.staff ? 'Создать тренировочную команду' : 'Создать команду' }}
              </button>
            </form>
            <span v-if="crestOwner" class="small" role="status">
              Этот герб уже у команды «{{ crestOwner.name }}». Выберите другой.
            </span>
          </template>
          <span v-else-if="!incoming.length" class="small text-muted"
            >Все команды созданы. Попросите капитана пригласить вас.</span
          >
        </article>
        <div v-if="data.staff && (canAddBot || learners.length)" class="rowline">
          <div class="actions">
            <h2>Команды · {{ data.teams.length }}</h2>
            <span v-if="learners.length" role="status" class="small text-muted">
              Готовы <strong>{{ readyCount }} из {{ learners.length }}</strong>
            </span>
          </div>
          <button v-if="canAddBot" type="button" class="btn btn-outline-secondary" :disabled="busy" @click="act('demo')">Добавить бота</button>
        </div>
        <div v-if="!data.teams.length" class="agp-card p-4">
          <h2>Участники собираются</h2>
          Капитан создаёт команду и приглашает ребят из лобби. Каждый выбирает роль и пишет свою
          программу.
        </div>
        <section v-else class="team-list" aria-label="Команды">
          <article
            v-for="team in sortedTeams"
            :key="team.id"
            class="agp-card team-card"
            :class="{ mine: own === team }"
          >
            <RouterLink
              class="team-link"
              :to="{ path: route.path, query: { team: team.id } }"
              :aria-label="'Открыть команду «' + team.name + '»'"
            >
              <TeamCrest :symbol="team.crest" />
              <div class="team-summary">
                <div class="team-headline">
                  <h2 :title="team.name">{{ team.name }}</h2>
                  <span v-if="!canChallenge(team) && !issues(team).length" class="mark-status" :class="{ ok: team.ready }">{{ status(team) }}</span>
                  <span v-else-if="canChallenge(team)" class="small text-muted">Дуэль</span>
                </div>
                <span class="team-members" :title="teamMembers(team)">{{ teamMembers(team) }}</span>
                <span v-if="issues(team).length" class="readiness-issue" :title="issues(team).join(' · ')">
                  {{ issues(team)[0] }}<template v-if="issues(team).length > 1"> · ещё {{ issues(team).length - 1 }}</template>
                </span>
              </div>
              <AppIcon v-if="(!data.staff || data.locked) && !canChallenge(team)" name="next" />
            </RouterLink>
            <button v-if="canChallenge(team)" type="button" class="btn btn-sm btn-outline-primary challenge"
              :aria-label="'Вызвать на дуэль · ' + team.name" :disabled="busy"
              @click="duel({ opponent_team_id: team.id }, false)">Вызвать</button>
            <ActionMenu
              v-if="data.staff && !data.locked"
              compact
              :label="'Действия команды «' + team.name + '»'"
              :items="teamActions(team, busy)"
              @select="selectTeamAction($event, team)"
            />
          </article>
        </section>
        <section class="agp-card p-3 free-players" aria-labelledby="free-heading">
          <h2 id="free-heading">Без команды · {{ free.length }}</h2>
          <p v-if="!free.length" class="text-muted small mb-0 mt-1">Свободных участников пока нет.</p>
          <ul v-else class="free-list list-unstyled mb-0">
            <li v-for="[uid, m] in free" :key="uid" class="person rowline">
              <span>{{ m.name }}{{ uid === data.me ? ' (вы)' : '' }}</span>
              <div v-if="canInvite" class="actions">
                <button v-if="invited(uid)" class="btn btn-sm btn-outline-secondary" :disabled="busy" @click="act('revoke', { target: invited(uid) })">
                  Отозвать
                </button>
                <button v-else class="btn btn-sm btn-outline-primary" :disabled="busy" @click="act('invite', { target: uid })">Пригласить</button>
              </div>
            </li>
          </ul>
        </section>
      </template>
      <!-- Keep the draft's selection, scroll and undo stack while reading the rules. -->
      <div v-if="own && (tab === 'code' || (tab === 'rules' && openedEditor))" v-show="tab === 'code'" class="stack editor-space" :class="{ 'expanded-editor': writing }">
        <p v-if="!me?.character && !data.locked" class="mb-0 small text-muted">
          <template v-if="hasCovers && !publishedCount && data.size > 1">
            Выберите роль → опубликуйте код → заполните ещё {{ data.size - 1 }}
            {{ countWord(data.size - 1, 'место', 'места', 'мест') }} или пригласите игроков.
          </template>
          <template v-else>Выберите {{ canPrepare ? 'основную роль' : 'свободную роль' }}. Для первой пробы подойдёт стартовый шаблон.</template>
        </p>
        <div class="rowline editor-toolbar">
          <div class="program-picker">
            <label v-if="member?.positions || hasCovers" class="position-choice">
              <strong>Место {{ seatNumber }}</strong>
              <select aria-label="Место в команде" :value="me?.slot" :disabled="busy"
                @change="pickPosition">
                <option v-for="position in myPlayers" :key="position.slot" :value="position.slot">
                  Место {{ slots.indexOf(position.slot) + 1 }} · {{ position.character ? roleName(position.character) : position.covered ? 'Свободно' : 'Моё место' }}{{ position.published ? ' ✓' : '' }}
                </option>
              </select>
              <AppIcon name="next" />
            </label>
            <label v-if="choosingReserve" class="position-choice">
              <strong>{{ roleName(me?.character) }} {{ editingReserve ? '· запас' : '· основа' }}</strong>
              <select aria-label="Роль" :value="me?.character" :disabled="data.locked || busy" @change="pickProgram">
                <option v-for="role in data.types" :key="role.key" :value="role.key">
                  {{ role.title }} · {{ role.key === primary?.character ? 'основная роль' : 'в запасе' }}{{ publication(role.key) ? ' · v' + publication(role.key) : '' }}
                </option>
              </select>
              <AppIcon name="next" />
            </label>
            <div v-else class="roles" role="group" aria-label="Роль">
            <button
              v-for="role in data.types"
              :key="role.key"
              :disabled="data.locked || busy"
              :aria-disabled="roleTaken(role.key) || undefined"
              :aria-label="roleTaken(role.key) ? role.title : undefined"
              :aria-describedby="roleTaken(role.key) ? 'held-' + role.key : undefined"
              @mouseenter="dismissedRole = ''"
              @focus="dismissedRole = ''"
              @keydown.esc="dismissedRole = role.key"
              :aria-pressed="role.key === me?.character"
              @click="choose(role.key)"
            >
              {{ role.title }}
              <template v-if="roleTaken(role.key)">
                <AppIcon name="lock" />
                <span :id="'held-' + role.key" role="tooltip" class="role-tooltip"
                  :class="{ dismissed: dismissedRole === role.key }">
                  <span class="visually-hidden">Роль занята.</span>
                  <span v-for="player in occupiedRoles.get(role.key)" :key="player.slot">
                    {{ player.name }} · место {{ slots.indexOf(player.slot) + 1 }}
                  </span>
                </span>
              </template>
            </button>
            </div>
          </div>
          <template v-if="me?.character">
            <div class="save-state" role="status">
              <span v-if="previewing">Только просмотр</span>
              <button v-else-if="conflict" class="btn btn-sm btn-outline-danger" @click="comparing = true">Сравнить версии</button>
              <strong v-else-if="saveFailed || (dirty && data.locked)" class="text-danger">Не сохранено</strong>
              <span v-else-if="saving || dirty">Сохранение…</span>
              <span v-else-if="version" class="version-label" :class="{ template: !me.revision && !me.published }">
                <span><AppIcon v-if="me.revision" name="check" /> {{ version.label }}</span>
                <span>{{ version.detail }}</span>
              </span>
              <small v-if="!previewing && copyFailed && dirty" class="text-danger">Нет копии в браузере</small>
              <small v-else-if="!previewing && (saveFailed || saving || dirty) && me.published">
                {{ editingReserve ? 'В запасе' : 'Играет' }} v{{ me.published }}
              </small>
            </div>
            <EditorFocus v-model="writing" />
            <div v-if="!data.locked && !previewing" class="actions editor-actions">
              <button v-if="saveFailed && !conflict" class="btn btn-outline-danger" :disabled="busy" @click="saveNow">
                Повторить сохранение
              </button>
              <TurnCheck v-if="tab === 'code' && Object.hasOwn(turnCatalog.clients, gameSlug)"
                :game="gameSlug"
                :can-practice="supportsDuel" :practice-busy="busy" @practice="openBots('practice')"
                :can-ask="tutor?.canAskCheck" :waiting="tutor?.waiting"
                @checked="tutor?.rememberCheck($event)" @ask="tutor?.askCheck($event)"
                :scope="checkScope" :key="checkScope"
                :character="me.character" :code="code" @line="showCheckLine" />
              <button v-else-if="supportsDuel" class="btn btn-outline-primary" :disabled="busy" @click="openBots('practice')">
                Проверить с ботами
              </button>
              <button v-if="editingReserve && me.published" class="btn btn-outline-primary" :disabled="busy || occupiedRoles.has(me.character)" @click="makePrimary">
                {{ occupiedRoles.has(me.character) ? 'Лимит в команде' : 'Сделать основной' }}
              </button>
              <button v-if="published" type="button" class="btn publish is-published" disabled>
                <AppIcon name="check" /> Опубликовано
              </button>
              <button v-else class="btn btn-primary publish" :aria-label="publishTitle" :disabled="busy || !!conflict" @click="publish">
                <span :class="editingReserve ? 'reserve-label' : 'publish-label'">{{ publishTitle }}</span>
                <span v-if="editingReserve" class="reserve-short">В запас</span>
                <span v-else class="publish-short">Опубликовать</span>
              </button>
            </div>
          </template>
        </div>
        <article v-if="me?.character" class="stack work">
          <h2 class="visually-hidden">{{ roleName(me.character) }} · Python</h2>
          <PublicationHistory v-if="me.slot" v-model="previewing"
            :path="path + '/teams/' + encodeURIComponent(own.id) + '/published/' + encodeURIComponent(me.slot) + '/' + encodeURIComponent(me.character)"
            :role="roleName(me.character)" :seat="showSeatProgress ? seatNumber : undefined"
            :published="me.published" :revision="me.revision" :locked="data.locked" :busy="busy"
            :draft="code" :draft-published="published" :unsaved="dirty || saving || !!conflict"
            @restore="restorePublication" />
          <CodeEditor v-show="!previewing" ref="tutorEditor" :error-line="checkLine"
            :key="(me.slot || '') + ':' + me.character"
            :model-value="code"
            :readonly="data.locked"
            @update:model-value="change"
            @run="publish"
          />
          <details v-if="!previewing && me.revision && !data.locked" class="small">
            <summary>Стартовый шаблон</summary>
            <pre class="mt-2">{{ starter(me) }}</pre>
          </details>
          <small v-if="data.locked">Редактор откроется для изменений после возобновления тренировки.</small>
          <div v-else-if="!previewing" class="version-info small">
            <details>
              <summary>
                <template v-if="editingReserve">В матче · {{ roleName(primary?.character) }}{{ primary?.published ? ' · v' + primary.published : ' после публикации' }}</template>
                <template v-else>Какая версия играет</template>
              </summary>
              <template v-if="supportsDuel">
                <template v-if="own.training_only">Проба запускает все черновики против ботов. Для пустых мест берём стартовые шаблоны.</template>
                <template v-else>В пробе с ботами играет открытый черновик.</template>
              </template>
              В матче играет опубликованный код основной роли.
              <template v-if="canPrepare">Запасную роль можно сделать основной после публикации.</template>
              <template v-else>При смене роли опубликуйте программу заново.</template>
            </details>
          </div>
        </article>
        <p v-else-if="data.locked" class="mb-0 text-muted">Выбрать роль можно после возобновления тренировки.</p>
      </div>
      <article v-if="tab === 'rules'" class="agp-card p-3 p-md-4">
        <GuideBook v-if="pages.length" :pages="pages" :game-slug="gameSlug">
          <template #actions="{ section }">
            <PublicDocsLink :game-slug="gameSlug" :section="section" />
          </template>
        </GuideBook>
        <template v-else>
          <PublicDocsLink v-if="gameSlug" class="float-end" :game-slug="gameSlug" />
          <MarkdownContent :source="rules" :game-slug="gameSlug" navigation="page" />
        </template>
      </article>
      <template v-if="tab === 'matches'">
        <TeamMatchList
          heading="Текущие матчи"
          :matches="current"
          :highlight="own?.id"
          :empty="
            active
              ? 'Тренировки приостановлены на время турнира.'
              : 'Сейчас матчей нет. В очереди — ' +
                queueSize +
                '. Капитан может поставить готовую команду в очередь или вызвать соперника из его карточки.'
          "
        />
        <TeamMatchList
          heading="Завершённые тренировки"
          :matches="history"
          :highlight="own?.id"
          empty="Здесь появятся повторы пробных матчей, дуэлей и тренировок."
        />
      </template>
      <template v-if="tab === 'series'">
        <article v-if="data.staff && !active && !data.locked" class="agp-card p-4 stack series-setup">
          <h2>Зачётная серия</h2>
          <p class="mb-0 text-muted">Можно выбрать готовые команды. Составы и опубликованные версии программ фиксируются на весь турнир.</p>
          <div class="series-count">
            <strong role="status">Выбрано {{ selected.length }}<template v-if="selected.length < data.bounds[0]">, нужно хотя бы {{ data.bounds[0] }}</template></strong>
            <button type="button" class="series-jump" v-if="selected.length" @click="goToPresentation">К настройкам показа ↓</button>
          </div>
          <div class="cup-entrants">
            <label v-for="team in entrants" :key="team.id" :class="{ unavailable: !team.ready }">
              <input v-model="chosen" type="checkbox" :value="team.id" :disabled="!team.ready" />
              <TeamCrest :symbol="team.crest" />
              <span>{{ team.name }}<small v-if="!team.ready" class="d-block text-muted">{{ status(team) }}</small></span>
            </label>
          </div>
          <button
            class="btn btn-outline-secondary align-self-start"
            :disabled="!eligible.length"
            @click="chosen = eligible.map((t) => t.id)"
          >
            Выбрать все готовые
          </button>
          <p v-if="selected.length >= data.bounds[0]" class="mb-0">
            {{ selected.length }} {{ countWord(selected.length, 'матч', 'матча', 'матчей') }} по {{ width }}
            {{ countWord(width, 'команде', 'команды', 'команд') }}. Каждая команда сыграет {{ width }}
            {{ countWord(width, 'раз', 'раза', 'раз') }} со сменой позиций.
          </p>
          <div ref="presentationSettings">
            <CompetitionPresentationPicker v-model="presentation" :closed-lineups="withSelection" />
          </div>
          <div v-if="estimate && selected.length >= data.bounds[0]" class="estimate" role="status">
            <strong>Показ серии ≈ {{ estimate.duration }}</strong>
            <span v-if="presentation === 'hosted' && faster">при 1× · {{ faster.duration }} при 2×</span>
            <small>{{ estimate.observed ? 'По прошлым матчам' : 'По лимиту игры' }} · {{ estimate.turns }}
              {{ countWord(estimate.turns, 'ход', 'хода', 'ходов') }} на матч. Без пауз и времени расчёта.</small>
          </div>
          <label v-if="data.closed_lineups && presentation === 'hosted'" class="lineup-option">
            <input type="checkbox" v-model="closedLineups" />
            <span><strong>Закрытый выбор ролей перед каждым матчем</strong>
              <small>У команд 20 секунд на выбор программ. Составы откроются одновременно.</small>
              <small v-if="closedLineups">Первая готовая команда получает инициативу. {{ data.closed_lineups.initiative }}</small>
            </span>
          </label>
          <button
            class="btn btn-primary align-self-start"
            :disabled="busy || selected.length < data.bounds[0]"
            @click="start"
          >
            Начать зачётную серию
          </button>
        </article>
        <SeriesTable v-if="active" :competition="active" />
        <article v-if="!active && !data.staff && !data.locked" class="agp-card p-3 rowline">
          <div>
            <h2>{{ own?.ready ? 'Команда готова к турниру' : 'Подготовка к турниру' }}</h2>
            <p class="mt-1 mb-0 text-muted">
              <template v-if="!own">Создайте команду или примите приглашение капитана. </template>
              <template v-else>Опубликовано программ — {{ publishedCount }} из {{ data.size }}. </template>
              Преподаватель выбирает готовые команды и запускает серию.
            </p>
          </div>
          <RouterLink v-if="own && needsPublication" class="btn btn-primary" :to="tabTarget('code')">
            {{ member?.character ? 'Открыть редактор' : 'Выбрать роль' }}
          </RouterLink>
          <RouterLink v-else class="btn btn-outline-primary" :to="tabTarget('teams')">К командам</RouterLink>
        </article>
        <p v-else-if="!series.length && data.locked" class="text-muted">В этом лобби ещё не было турниров.</p>
        <section v-if="pastSeries.length" class="cup-history" aria-label="Турниры">
          <h2>Турниры <span class="text-muted">· {{ pastSeries.length }}</span></h2>
          <RouterLink
            v-for="cup in pastSeries"
            :key="cup.competition_id"
            class="agp-card cup-link"
            :to="'/competitions/' + cup.competition_id"
          >
            <AppIcon name="trophy" />
            <span>
              <strong>{{ cup.title }}</strong>
              <small class="d-block text-muted">
                <template v-if="cup.created_at">{{ tournamentDate(cup) }} · </template>
                {{ cup.entrants.length }} {{ countWord(cup.entrants.length, 'команда', 'команды', 'команд') }}
              </small>
            </span>
            <span class="cup-outcome">
              <template v-if="cup.status === 'finished' && cup.winner_team_ids.length">
                <span class="text-muted">{{ cup.winner_team_ids.length > 1 ? 'Победители' : 'Победитель' }}</span>
                <strong v-for="key in cup.winner_team_ids" :key="key">
                  <TeamCrest :symbol="cup.participant_crests?.[key]" />
                  {{ cup.participant_names?.[key] || teamName(key) }}
                </strong>
              </template>
              <template v-else>{{ tournamentStatus[cup.status] }}</template>
            </span>
            <AppIcon name="next" />
          </RouterLink>
        </section>
      </template>
    </template>
  </section>
</template>

<script setup lang="ts">
import EditorFocus from '../components/EditorFocus.vue';
import BotDuelDialog from '../components/BotDuelDialog.vue';
import LobbyHero from '../components/LobbyHero.vue';
import ActionMenu from '../components/ActionMenu.vue';
import LobbyManagementMenu from '../components/LobbyManagementMenu.vue';
import TeamActionDialog from '../components/TeamActionDialog.vue';
import { gameProfile } from '../lib/gameProfile';
import { locksLobby, teamActions } from '../lib/lobbyActions';
import CompetitionPresentationPicker from '../components/CompetitionPresentationPicker.vue';
import CompetitionShowLink from '../components/CompetitionShowLink.vue';
import { computed, nextTick, ref, onMounted, onUnmounted, watch } from 'vue';
import { onBeforeRouteLeave, useRouter, useRoute } from 'vue-router';
import ArenaTutor from '../components/ArenaTutor.vue';
import turnCatalog from 'virtual:arena-turn-catalog';
import TurnCheck from '../components/TurnCheck.vue';
import CodeEditor from '../components/CodeEditor.vue';
import PublicationHistory from '../components/PublicationHistory.vue';
import DraftComparison from '../components/DraftComparison.vue';
import { readCopy, storeCopy, type Draft } from '../lib/draftRecovery';
import DeletedLobbyNotice from '../components/DeletedLobbyNotice.vue';
import GuideBook from '../components/GuideBook.vue';
import { guidePages } from '../lib/guidePages';
import PublicDocsLink from '../components/PublicDocsLink.vue';
import MarkdownContent from '../components/MarkdownContent.vue';
import LobbyGuardMonitor from '../components/LobbyGuardMonitor.vue';
import { showStatus, showView } from '../lib/competitionShow';
import LineupDesk from '../components/LineupDesk.vue';
import SeriesTable from '../components/SeriesTable.vue';
import {
  ApiError,
  request,
  joinLobbyAsUser,
  setLobbyStatus,
  deleteLobby,
  getLobby,
  getGame,
  getGameDocs,
  getGameTemplates,
  listCompetitions,
  startLobbyCompetition,
  createLobbyDuel,
  type DuelOpponent,
  type LobbyDto,
  type CompetitionDto,
  type CompetitionPresentationMode,
} from '../lib/api';

import type { Roster, Position, Team } from '../lib/teamLobby';
import {
  activePosition,
  fullRoles,
  reserveProgram,
  templateSlot,
  draftKey,
  rosterPlayers,
  teamTournaments,
  statusText, readiness, seriesEstimate,
  programVersion,
  versionLabel,
  publishLabel,
  tournamentTeams,
  tournamentDate,
  tournamentStatus,
  trainingMatches,
} from '../lib/teamLobby';
import TeamCrest from '../components/TeamCrest.vue';
import TeamCrestPicker from '../components/TeamCrestPicker.vue';
import { suggestedCrest, type CrestId } from '../lib/teamCrests';
import TeamDetails from '../components/TeamDetails.vue';
import TeamMatchList from '../components/TeamMatchList.vue';
import { countWord } from '../lib/countWord';
import CardLink from '../components/CardLink.vue';
import AppIcon from '../components/AppIcon.vue';

const tutorEditor = ref<InstanceType<typeof CodeEditor>>();
const tutor = ref<InstanceType<typeof ArenaTutor>>();
const props = defineProps<{ initial: LobbyDto }>();
const router = useRouter(),
  route = useRoute();
const lobby = ref(props.initial),
  id = lobby.value.lobby_id,
  path = '/lobbies/' + id + '/roster';
const data = ref<Roster>(),
  series = ref<CompetitionDto[]>([]);
const active = computed(() =>
  series.value.find(locksLobby),
);
const activeMatch = computed(() => {
  const competition = active.value;
  const show = competition?.hosted_show;
  if (!competition || !show || ['intro', 'podium', 'final', 'break'].includes(show.phase)) return '';
  return showView(competition, show)?.title;
});
const mode = computed(() => {
  if (active.value?.hosted_show?.phase === 'final') return 'Итоги турнира';
  if (active.value?.hosted_show) return 'Турнир · ' + showStatus(active.value.hosted_show);
  if (active.value?.status === 'completed') return 'Матчи сыграны · итоги турнира';
  if (active.value?.status === 'paused') return 'Турнир на паузе';
  if (active.value) return 'Идёт турнир';
  if (lobby.value.status === 'paused') return 'Тренировка на паузе';
  if (lobby.value.status === 'stopped') return 'Тренировка остановлена';
  if (data.value?.locked) return 'Лобби закрыто';
  return 'Тренировка';
});
const selectedSlot = ref(typeof route.query.slot === 'string' ? route.query.slot : ''),
  slots = ref<string[]>([]),
  demoLineup = ref<string[]>([]);
const member = computed(() => data.value?.members[data.value.me]);
const roleActions = computed(() => {
  if (!data.value?.staff || data.value.locked || own.value) return [];
  return [member.value
    ? { id: 'observe', label: 'Выйти из списка игроков', disabled: busy.value }
    : { id: 'join', label: 'Участвовать как игрок', disabled: busy.value }];
});
const hero = ref<InstanceType<typeof LobbyHero>>();
const pastHero = ref(false);
const viewingCode = ref(false);
watch(hero, (header, _, onCleanup) => {
  if (!header) return;
  const observer = new IntersectionObserver(([entry]) => {
    pastHero.value = entry.boundingClientRect.bottom <= 72;
  }, { rootMargin: '-72px 0px 0px' });
  observer.observe(header.$el);
  onCleanup(() => observer.disconnect());
}, { flush: 'post' });
const reserve = ref(typeof route.query.program === 'string' ? route.query.program : '');
const canPrepare = computed(() => !!data.value?.closed_lineups && !member.value?.positions);
const primary = computed(() => activePosition(data.value, selectedSlot.value));
const me = computed(() => activePosition(data.value, selectedSlot.value, reserve.value));
const editingReserve = computed(() => !!reserve.value && me.value?.character !== primary.value?.character);
const version = computed(() => me.value && programVersion(me.value, editingReserve.value));
const publication = (key: string) => key === primary.value?.character
  ? primary.value?.published : primary.value?.reserves?.[key]?.published;
const own = computed(() => data.value?.teams.find((t) => t.id === member.value?.team_id));
const botMode = ref<'practice' | 'team'>();
const captain = computed(() => Boolean(own.value && own.value.captain === data.value?.me));
const occupied = computed(() => data.value?.teams.filter((t) => !t.training_only).length ?? 0);
const canAddBot = computed(() => !data.value?.locked && occupied.value < lobby.value.max_teams);
const sortedTeams = computed(() =>
  [...(data.value?.teams || [])].sort(
    (a, b) =>
      Number(b === own.value) - Number(a === own.value) ||
      Number(a.bot) - Number(b.bot) ||
      Number(a.training_only) - Number(b.training_only),
  ),
);
const lineups = computed(() => {
  const roster = data.value;
  return new Map(roster?.teams.map((t) => [t.id, rosterPlayers(t, roster, slots.value, demoLineup.value)]));
});
const players = (t: Team) => lineups.value.get(t.id) || [];
const myPlayers = computed(() => own.value ? players(own.value).filter(p => p.uid === data.value?.me) : []);
const showSeatHelp = ref(false);
const seatNumber = computed(() => slots.value.indexOf(me.value?.slot ?? '') + 1);
const nextPosition = computed(() => primary.value?.published && !editingReserve.value
  ? myPlayers.value.find(player => !player.published) : undefined);
const hasCovers = computed(() => myPlayers.value.some(p => p.covered));
const showSeatProgress = computed(() => tab.value === 'code' && !!own.value && !!(member.value?.positions || hasCovers.value));
const publishTitle = computed(() => {
  if (editingReserve.value) return 'Опубликовать в запас';
  return showSeatProgress.value ? publishLabel(data.value?.types.find(role => role.key === me.value?.character), seatNumber.value) : 'Опубликовать';
});
const needsPublication = computed(() => myPlayers.value.some(p => !p.published));
const participants = (team: Team) => players(team).filter(p => !p.covered);
const publishedCount = computed(() => own.value ? players(own.value).filter(p => p.published).length : 0);
const occupiedRoles = computed(() => fullRoles(data.value?.types ?? [], own.value ? players(own.value) : [], me.value?.slot));
const choosingReserve = computed(() => canPrepare.value && !!primary.value?.character);
const roleTaken = (key: string) => !choosingReserve.value && occupiedRoles.value.has(key);
const dismissedRole = ref('');
function teamMembers(team: Team) {
  if (team.bot) return 'Демонстрационная команда';
  const members = participants(team);
  if (team.training_only) return [members[0]?.name, 'Вне зачёта'].filter(Boolean).join(' · ');
  const free = (data.value?.size ?? 0) - members.length;
  const names = members.map((p) => p.uid === data.value?.me ? p.name + ' (вы)' : p.name);
  if (!own.value && !data.value?.locked && free > 0 && !issues(team).length) names.unshift('Свободно мест · ' + free);
  return names.join(' · ');
}
const queueSize = computed(
  () => data.value?.teams.filter((t) => t.queued && !lobby.value.playing_team_ids.includes(t.id)).length || 0,
);
const learners = computed(() => sortedTeams.value.filter(t => !t.bot && !t.training_only));
const readyCount = computed(() => learners.value.filter(t => t.ready).length);
const pending = computed(() => new Map((data.value?.teams ?? []).map(t => [
  t.id, readiness(t, players(t), slots.value, data.value!),
])));
const issues = (t: Team) => t.queued || lobby.value.playing_team_ids.includes(t.id) ? [] : pending.value.get(t.id) ?? [];
const status = (t: Team) => issues(t)[0] ?? statusText(t, lobby.value, participants(t).length, slots.value.length);
const supportsDuel = computed(() => !!data.value && data.value.bounds[0] <= 2 && data.value.bounds[1] >= 2);
const duelsOpen = computed(() => supportsDuel.value && !data.value?.locked &&
  lobby.value.kind === 'training' && ['open', 'running'].includes(lobby.value.status));
function canChallenge(team: Team) {
  return duelsOpen.value && !!own.value && captain.value && own.value.id !== team.id &&
    own.value.ready && team.ready && !lobby.value.playing_team_ids.includes(team.id) &&
    !lobby.value.playing_team_ids.includes(own.value.id);
}
const entrants = computed(() => tournamentTeams(data.value?.teams || []));
const eligible = computed(() => entrants.value.filter((t) => t.ready));
const chosen = ref<string[]>([]);
const selected = computed(() => eligible.value.filter((t) => chosen.value.includes(t.id)).map((t) => t.id));
const width = computed(() => Math.min(selected.value.length, data.value?.bounds[1] || 0));
const presentationSettings = ref<HTMLElement>();
function goToPresentation() {
  presentationSettings.value?.querySelector('select')?.focus({ preventScroll: true });
  presentationSettings.value?.scrollIntoView({ block: 'center' });
}
const presentation = ref<CompetitionPresentationMode>('sequential');
const closedLineups = ref(false);
const withSelection = computed(() => !!data.value?.closed_lineups && presentation.value === 'hosted' && closedLineups.value);
const frameMs = ref(500);
const estimate = computed(() => seriesEstimate(selected.value.length, presentation.value, 1, withSelection.value,
  frameMs.value, lobby.value.archived_match_groups, gameProfile(gameSlug.value).turns));
const faster = computed(() => seriesEstimate(selected.value.length, presentation.value, 2, withSelection.value,
  frameMs.value, lobby.value.archived_match_groups, gameProfile(gameSlug.value).turns));
const pastSeries = computed(() => series.value.filter((cup) => cup.competition_id !== active.value?.competition_id));
const tabs = computed(() => ({
  teams: 'Команды',
  ...(own.value ? { code: 'Код' } : {}),
  rules: 'Правила',
  matches: 'Тренировки',
  series: 'Турнир',
}));
const tab = computed(() => Object.keys(tabs.value).find((t) => t === route.query.tab) || 'teams');
function tabTarget(key: string) {
  const role = me.value?.character;
  const section = key === 'rules' && tab.value === 'code' && pages.value.some(page => page.id === role)
    ? role : undefined;
  if (key === 'code') return { path: route.path, query: { tab: key, slot: selectedSlot.value || undefined, program: reserve.value || undefined } };
  return { path: route.path, query: key === 'teams' ? {} : { tab: key, section } };
}
const detail = computed(() =>
  tab.value === 'teams' ? data.value?.teams.find((t) => t.id === route.query.team) : undefined,
);
watch(() => detail.value?.id, () => { viewingCode.value = false; });
const teamDialog = ref<{ id: string; action: 'rename' | 'crest' | 'disband' } | null>(null);
const targetTeam = computed(() => data.value?.teams.find((team) => team.id === teamDialog.value?.id));
watch(() => data.value?.locked, (locked) => { if (locked) teamDialog.value = null; });
function selectTeamAction(action: string, team: Team) {
  if (data.value?.locked || busy.value) return;
  if (action === 'rename' || action === 'crest' || action === 'disband') {
    teamDialog.value = { id: team.id, action };
  } else {
    void act(action, { team_id: team.id });
  }
}
const incoming = computed(() =>
  Object.entries(data.value?.invites || {}).filter(([, v]) => v.to === data.value?.me),
);
const free = computed(() => Object.entries(data.value?.members || {}).filter(([, m]) => !m.team_id));
const canInvite = computed(
  () =>
    captain.value &&
    own.value &&
    !own.value.training_only &&
    data.value &&
    !data.value.locked &&
    participants(own.value).length < data.value.size,
);
const invited = (uid: string) =>
  Object.entries(data.value?.invites || {}).find(([, v]) => v.to === uid && v.team_id === own.value?.id)?.[0];
const teamName = (key: string) =>
  data.value?.teams.find((t) => t.id === key)?.name ||
  lobby.value.participant_stats.find((s) => s.team_id === key)?.display_name ||
  'Команда выбыла';
const roleName = (key?: string) =>
  data.value?.types.find((t) => t.key === key)?.title || 'Выбирает роль';
const current = computed(() =>
  trainingMatches(lobby.value.current_match_groups, teamName, own.value?.id, detail.value?.id),
);
const history = computed(() =>
  trainingMatches(lobby.value.archived_match_groups, teamName, own.value?.id, detail.value?.id),
);
const pickedCrest = ref<CrestId>();
const crest = computed(() => {
  const available = suggestedCrest(data.value?.teams ?? []);
  // If the last symbol is claimed while the form is open, fall back to a numbered shield.
  return available && (pickedCrest.value ?? available);
});
const crestOwner = computed(() => crest.value && data.value?.teams.find((team) => team.crest === crest.value));
const name = ref(''),
  deleted = ref(false),
  code = ref(''),
  dirty = ref(false),
  saving = ref(false),
  saveFailed = ref(false),
  error = ref(''),
  refreshError = ref(''),
  note = ref(''),
  busy = ref(false),
  gameTitle = ref(''),
  gameSlug = ref(''),
  rules = ref('');
const published = computed(() => !dirty.value && !saving.value && !!me.value?.draft_published);
const conflict = ref<Draft>();
const comparing = ref(false);
const copyFailed = ref(false);
let baseRevision = 0;
const copyKey = computed(() => data.value && me.value?.character ? draftKey(id, data.value, me.value) : '');
function backup() {
  if (copyKey.value && dirty.value)
    copyFailed.value = !storeCopy(copyKey.value, { code: code.value, revision: baseRevision });
}
function synced(remote: Draft, key: string) {
  code.value = remote.code;
  baseRevision = remote.revision;
  dirty.value = saveFailed.value = copyFailed.value = comparing.value = false;
  conflict.value = undefined;
  if (key) storeCopy(key);
}
function useRemote() {
  if (!conflict.value || busy.value) return;
  synced(conflict.value, copyKey.value);
  error.value = '';
}
function keepLocal() {
  if (!conflict.value || busy.value || data.value?.locked) return;
  baseRevision = conflict.value.revision;
  conflict.value = undefined;
  comparing.value = false;
  backup();
  return saveNow();
}
const writing = ref(false);
watch(tab, value => { if (value !== 'code') writing.value = false; });
const openedEditor = ref(false);
watch(tab, value => { if (value === 'code') openedEditor.value = true; }, { immediate: true });
const checkLine = ref<number>();
const checkScope = computed(() => [id, data.value?.me, me.value?.slot, me.value?.character].join(':'));
const previewing = ref(false);
watch([checkScope, () => own.value?.id, editingReserve, conflict, tab], () => { previewing.value = false; });
async function showTutorLine(line: number) {
  previewing.value = false;
  const scope = checkScope.value;
  if (tab.value !== 'code') await router.push(tabTarget('code'));
  await nextTick();
  if (scope === checkScope.value && tab.value === 'code') tutorEditor.value?.focusLine(line);
}
function showCheckLine(line: number) {
  checkLine.value = line;
  tutorEditor.value?.focusLine(line);
}
watch([code, () => me.value?.slot, () => me.value?.character, () => data.value?.locked], () => {
  checkLine.value = undefined;
});
// The lobby banner above the tabs already shows the game's cover.
const pages = computed(() => guidePages(rules.value.replace(/^!\[[^\n\]]*\]\(renderer\/splash\.webp\)\s*$/m, '')));
let templates: Record<string, string> = {},
  timer = 0,
  auto = 0,
  serial = 0,
  refreshing = false;
function starter(position?: Position) {
  return templates[templateSlot(position, slots.value, demoLineup.value)] ?? '';
}
function display(next: Roster, slot = selectedSlot.value, role = reserve.value) {
  const author = next.members[next.me];
  const base = activePosition(next, slot);
  if (!base?.character || !reserveProgram(base, role) || (data.value && author?.team_id !== member.value?.team_id))
    role = '';
  const after = activePosition(next, slot, role);
  const key = after?.character ? draftKey(id, next, after) : '';
  const same = !!key && key === copyKey.value;
  const remote: Draft = { revision: after?.revision ?? 0, code: after?.revision ? after.code ?? '' : starter(after) };
  if (!same) {
    backup();
    const saved = key ? readCopy(key) : undefined;
    conflict.value = undefined;
    comparing.value = saveFailed.value = copyFailed.value = false;
    if (saved && saved.code !== remote.code) {
      code.value = saved.code;
      baseRevision = saved.revision;
      dirty.value = true;
      // Even if the revision still matches, restoring is an explicit decision.
      conflict.value = remote;
      comparing.value = true;
    } else {
      synced(remote, key);
    }
  } else if (dirty.value) {
    if (remote.code === code.value) synced(remote, key);
    else if (remote.revision !== baseRevision || conflict.value) {
      clearTimeout(auto);
      if (!conflict.value || conflict.value.revision !== remote.revision) comparing.value = true;
      conflict.value = remote;
    }
  } else if (baseRevision !== remote.revision || code.value !== remote.code) {
    synced(remote, key);
  }
  reserve.value = role;
  selectedSlot.value = author?.positions || (after?.slot && author?.covers?.[after.slot]) ? after?.slot || '' : '';
  data.value = next;
  if ((route.query.team && !detail.value) || (route.query.tab === 'code' && !own.value))
    void router.replace(tabTarget('teams'));
  else if (route.query.tab === 'code' && ((route.query.program || '') !== role || (route.query.slot || '') !== selectedSlot.value))
    void router.replace({ path: route.path, query: { ...route.query, program: role || undefined, slot: selectedSlot.value || undefined } });
}
watch(
  () => [route.query.team, route.query.tab],
  () => {
    note.value = '';
    if (route.query.team || tab.value === 'code') window.scrollTo({ top: 0 });
  },
);
function settingsSaved(updated: LobbyDto) {
  serial++;
  lobby.value = updated;
  error.value = '';
  note.value = 'Настройки лобби сохранены.';
}
function changeStatus(status: 'open' | 'stopped') {
  if (!data.value?.staff || active.value) return;
  return perform(async () => {
    await flush();
    lobby.value = await setLobbyStatus({ lobby_id: id, status });
    display(await request<Roster>(path));
  });
}
function removeLobby() {
  if (!data.value?.staff || active.value) return;
  return perform(async () => {
    await flush();
    await deleteLobby(id);
    await router.replace('/lobbies');
  });
}
function join() {
  return perform(async () => {
    lobby.value = await joinLobbyAsUser({ lobby_id: id });
    display(await request<Roster>(path));
    await router.push(tabTarget('teams'));
  });
}
async function pickPosition(event: Event) {
  const menu = event.target as HTMLSelectElement;
  await editPosition(menu.value);
  menu.value = me.value?.slot ?? '';
}
async function pickProgram(event: Event) {
  const menu = event.target as HTMLSelectElement;
  await choose(menu.value);
  menu.value = me.value?.character ?? '';
}
function editPosition(slot: string) {
  return perform(async () => {
    await flush();
    if (data.value) display(data.value, slot, '');
    if (tab.value !== 'code') await router.push(tabTarget('code'));
  });
}
function choose(character: string) {
  if (roleTaken(character) || me.value?.character === character) return;
  if (!canPrepare.value || !primary.value?.character) return act('choose', { character, slot: selectedSlot.value });
  return perform(async () => {
    await flush();
    if (data.value) display(data.value, selectedSlot.value, character);
  });
}
function makePrimary() {
  if (editingReserve.value) return act('choose', { character: me.value?.character, slot: selectedSlot.value });
}
function change(value: string) {
  if (code.value === value) return;
  note.value = '';
  code.value = value;
  dirty.value = true;
  saveFailed.value = false;
  backup();
  if (conflict.value?.code === value) useRemote();
  if (!conflict.value) scheduleSave();
}
let pendingAutosave: Promise<void> | undefined;
function scheduleSave(delay = 750) {
  clearTimeout(auto);
  auto = window.setTimeout(() => {
    if (!dirty.value || conflict.value || deleted.value || data.value?.locked || busy.value) return;
    pendingAutosave = perform(() => flush()).finally(() => { pendingAutosave = undefined; });
  }, delay);
}
function message(e: unknown) {
  error.value = e instanceof ApiError ? e.details : e instanceof Error ? e.message : 'Не удалось обновить лобби';
}
async function refresh() {
  if (deleted.value || busy.value || refreshing) return;
  refreshing = true;
  const stamp = serial;
  try {
    const [next, live, comps] = await Promise.all([
      request<Roster>(path),
      getLobby(id),
      listCompetitions({ lobby_id: id }),
    ]);
    if (stamp !== serial) return;
    display(next);
    lobby.value = live;
    series.value = comps;
    refreshError.value = '';
  } catch (e) {
    if (stamp === serial) {
      if (e instanceof ApiError && e.status === 404 && e.code === 'not_found') {
        deleted.value = true;
        clearTimeout(auto);
        clearInterval(timer);
        return;
      }
      refreshError.value = data.value
        ? 'Не удалось обновить лобби. Пробуем снова…'
        : e instanceof Error ? e.message : 'Не удалось загрузить лобби. Пробуем снова…';
    }
  } finally {
    refreshing = false;
  }
}
const send = (action: string, extra: object = {}) =>
  request<Roster>(path, { method: 'POST', body: JSON.stringify({ action, ...extra }) });
async function flush(force = false) {
  clearTimeout(auto);
  if (!me.value?.character || (!dirty.value && (!force || me.value.revision))) return;
  if (conflict.value) {
    comparing.value = true;
    throw new Error('Сначала выберите версию черновика в разделе «Код».');
  }
  const text = code.value;
  const key = copyKey.value;
  saving.value = true;
  saveFailed.value = false;
  try {
    const next = await send('draft', {
      character: me.value.character,
      reserve: editingReserve.value,
      revision: baseRevision,
      code: text,
      slot: selectedSlot.value,
    });
    const saved = activePosition(next, selectedSlot.value, reserve.value);
    if (key && saved?.character && draftKey(id, next, saved) === key) {
      baseRevision = saved.revision ?? baseRevision;
      dirty.value = text !== code.value;
      if (dirty.value) backup();
      else synced({ revision: baseRevision, code: text }, key);
    }
    display(next);
  } catch (e) {
    saveFailed.value = true;
    // Leave revision conflicts to the user. Retry only temporary failures.
    if (dirty.value && (e instanceof TypeError || (e instanceof ApiError && e.status >= 500))) scheduleSave(5000);
    throw e;
  } finally {
    saving.value = false;
  }
}
async function perform(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  serial++;
  error.value = '';
  note.value = '';
  try {
    await fn();
  } catch (e) {
    if (e instanceof ApiError && e.code === 'stale_draft') {
      dirty.value = saveFailed.value = true;
      backup();
      try {
        display(await request<Roster>(path));
        if (!conflict.value) message(e);
      } catch {
        message(e);
      }
    } else if (!conflict.value || tab.value !== 'code') message(e);
  } finally {
    busy.value = false;
    if (dirty.value && !saveFailed.value && !conflict.value) scheduleSave();
  }
}
function saveNow() {
  return perform(() => flush(true));
}
function act(action: string, extra: object = {}) {
  return perform(async () => {
    await flush();
    display(await send(action, extra));
    if (action === 'create' || action === 'create_training') {
      name.value = '';
      pickedCrest.value = undefined;
    }
    if (action === 'create_training') await router.push(tabTarget('code'));
    if (action === 'refresh_demo') note.value = 'Программы бота обновлены.';
    if (action === 'disband' || action === 'leave') await router.replace(tabTarget('teams'));
  });
}
function restorePublication(publicationId: number, version: number) {
  const position = me.value;
  if (!previewing.value || !position?.character || !own.value || data.value?.locked ||
      dirty.value || saving.value || conflict.value) return;
  const params = {
    team_id: own.value.id, slot: position.slot, character: position.character, reserve: editingReserve.value,
    revision: baseRevision, published_revision: position.published, publication_id: publicationId,
  };
  return perform(async () => {
    try {
      display(await send('restore', params));
    } catch (e) {
      if (!(e instanceof ApiError && e.code === 'stale_draft')) throw e;
      display(await request<Roster>(path));
      throw new Error('Черновик изменился в другой вкладке. Проверьте его перед восстановлением.');
    } finally {
      previewing.value = false;
    }
    note.value = 'Версия v' + version + ' восстановлена в черновик. Публикация не изменилась.';
  });
}
function publish() {
  if (previewing.value || data.value?.locked || published.value) return;
  return perform(async () => {
    await flush(true);
    if (dirty.value) throw new Error('Во время сохранения код изменился. Проверьте его перед публикацией.');
    display(
      await send('publish', {
        character: me.value?.character,
        reserve: editingReserve.value,
        revision: me.value?.revision,
        slot: selectedSlot.value,
      }),
    );
  });
}
function openBots(mode: 'practice' | 'team') {
  error.value = '';
  botMode.value = mode;
}
async function duel(opponent: DuelOpponent, practice: boolean) {
  let run = '';
  await perform(async () => {
    await flush(practice);
    if (practice && member.value?.positions) {
      for (const pos of Object.values(member.value.positions)) {
        if (!pos.revision && pos.slot && pos.character) {
          display(
            await send('draft', {
              slot: pos.slot,
              character: pos.character,
              revision: 0,
              code: starter(pos),
            }),
          );
        }
      }
    }
    const role = practice && editingReserve.value ? me.value?.character : undefined;
    const practiceSlot = practice && !own.value?.training_only ? selectedSlot.value || undefined : undefined;
    run = (await createLobbyDuel(id, opponent, practice, role, practiceSlot)).run_id;
  });
  if (run) await router.push({ name: 'run-watch', params: { runId: run }, query: { back: route.fullPath } });
}
async function start() {
  await perform(async () => {
    const result = await startLobbyCompetition({
      lobby_id: id,
      title: lobby.value.title + ' · Серия ' + (series.value.length + 1),
      format: 'balanced_series',
      closed_lineups: withSelection.value,
      participant_selection: 'selected',
      team_ids: selected.value,
      match_size: width.value,
      tie_break_policy: 'shared_advancement',
      presentation_mode: presentation.value,
    });
    await router.push({
      name: presentation.value === 'hosted' ? 'competition-show' : 'competition',
      params: { competitionId: result.competition_id },
    });
  });
}
function warn(e: BeforeUnloadEvent) {
  if (dirty.value) {
    e.preventDefault();
    e.returnValue = '';
  }
}
onBeforeRouteLeave(async () => {
  if (pendingAutosave) await pendingAutosave;
  if (dirty.value && !deleted.value && !conflict.value) await saveNow();
  return !dirty.value || window.confirm('Выйти без сохранения последних изменений?');
});
onMounted(async () => {
  window.addEventListener('pagehide', backup);
  window.addEventListener('beforeunload', warn);
  try {
    const [game, docs, source] = await Promise.all([
      getGame(lobby.value.game_id),
      getGameDocs(lobby.value.game_id),
      getGameTemplates(lobby.value.game_id),
    ]);
    gameTitle.value = game.title;
    gameSlug.value = docs.slug;
    const version = game.versions.find((v) => v.version_id === lobby.value.game_version_id);
    demoLineup.value = version?.team_play?.demo_lineup ?? [];
    frameMs.value = version?.team_play?.frame_ms ?? 500;
    slots.value = version?.required_slot_keys ?? [];
    rules.value = docs.links.find((l) => l.content)?.content || docs.player_instruction || '';
    templates = Object.fromEntries(source.templates.map((t) => [t.slot_key, t.code]));
    await refresh();
    if (!deleted.value) timer = window.setInterval(refresh, 3000);
  } catch (e) {
    message(e);
  }
});
onUnmounted(() => {
  clearInterval(timer);
  clearTimeout(auto);
  backup();
  window.removeEventListener('pagehide', backup);
  window.removeEventListener('beforeunload', warn);
});
</script>
<style scoped>
.team-room { container: team-room / inline-size; }
.editor-actions .is-published:disabled {
  display: inline-flex; gap: .35rem; align-items: center; justify-content: center;
  background: var(--arena-success-soft); color: var(--agp-success);
  border-color: transparent; opacity: 1;
}
.room-actions .ready-action { background: #fff; color: #1747ae; border-color: #fff; }
.team-room,
.stack {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}
.rowline,
.room-tabs,
.actions,
.room-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.rowline {
  justify-content: space-between;
}
h2 {
  font-size: 1.04rem;
  margin: 0;
  font-weight: 700;
  overflow-wrap: anywhere;
}
.room-tabs {
  border-bottom: 1px solid #849abe44;
  gap: 18px;
}
.room-tabs a {
  color: inherit;
  background: none;
  border: 0;
  text-decoration: none;
  padding: 8px 0;
  font-weight: 600;
}
.room-tabs a[aria-current='page'] {
  color: var(--agp-primary);
  box-shadow: 0 2px var(--agp-primary);
}
.invitations {
  border-color: var(--agp-primary);
  overflow-wrap: anywhere;
}
.cup-banner > div:first-child {
  min-width: 0;
  overflow-wrap: anywhere;
}
.cup-banner .actions { gap: .5rem; }
.cup-banner .actions .btn { flex: auto; }
.invitations .rowline + .rowline {
  border-top: 1px solid var(--agp-border);
  margin-top: .75rem;
  padding-top: .75rem;
}
.invitations.reading {
  order: 1;
  position: sticky;
  bottom: .75rem;
  z-index: 4;
  max-height: 36dvh;
  overflow-y: auto;
  box-shadow: 0 4px 20px #071a3826;
}
.team-list,
.free-list {
  display: grid;
  gap: 14px;
}
.sticky-title { display: none; }
.readiness-issue { display: block; color: var(--agp-text); overflow-wrap: anywhere; margin-top: .2rem; font-size: .78rem; }
.estimate {
  display: flex;
  flex-wrap: wrap;
  gap: .3rem .6rem;
  align-items: center;
  font-size: .88rem;
  background: var(--agp-primary-soft);
  border-radius: .65rem;
  padding: .65rem .85rem;
}
.estimate small { flex: 1 0 100%; color: var(--agp-text-muted); }
.challenge { margin: 0 .6rem; }
.team-list {
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 19rem), 1fr));
  gap: 12px;
}
.team-card {
  display: flex;
  min-width: 0;
  align-items: center;
  transition: border-color .15s, background-color .15s;
}
.team-link {
  flex: 1;
  min-width: 0;
  display: grid;
  grid-template-columns: 2.8rem minmax(0, 1fr);
  grid-auto-flow: column;
  align-items: center;
  gap: 10px;
  min-height: 5rem;
  padding: 12px;
  color: var(--agp-text);
  text-decoration: none;
  border-radius: inherit;
}
.team-link:not(:last-child) { padding-right: 2px; }
.team-link:hover { color: var(--agp-text); }
.team-card :deep(.arena-menu-trigger) {
  margin-right: 5px;
  border-color: transparent;
  background: transparent;
  color: var(--agp-text-muted);
}
.team-card :deep(.arena-menu-trigger:is(:hover, :focus-visible, [aria-expanded='true'])) {
  color: var(--agp-primary);
  background: var(--agp-primary-soft);
}
.team-card:hover,
.team-card:focus-within {
  border-color: var(--agp-primary);
  background: var(--agp-surface-soft);
}
.team-card .team-crest { width: 100%; }
.team-link > svg:last-child { color: var(--agp-text-muted); width: 1rem; }
.team-headline {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: .45rem;
}
.team-card h2, .team-members {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.team-card h2 { font-size: .99rem; line-height: 1.4; }
.team-members {
  display: block;
  margin-top: .18rem;
  font-size: .83rem;
  color: var(--agp-text-muted);
}
.room-actions {
  --room-height: 36px;
  gap: 8px;
  justify-content: flex-end;
  font-size: .9rem;
  text-shadow: 0 1px 5px #061832;
  overflow-wrap: anywhere;
  max-width: 100%;
}
.room-mode,
.room-actions :deep(.room-action),
.room-actions :deep(.arena-menu-trigger) {
  display: inline-flex;
  align-items: center;
  min-height: var(--room-height);
  border: 1px solid #ffffff50;
  border-radius: 999px;
  padding: 6px 12px;
  font-size: .84rem;
  font-weight: 600;
  line-height: 1.4;
  color: white;
  background-color: #051837c9;
}
.room-actions:has(.own-team) .room-status { flex-basis: 100%; text-align: right; }
@media (max-width: 1000px) {
  .room-actions:has(.own-team) .room-status { text-align: left; }
}
.own-team {
  display: inline-flex;
  align-items: center;
  gap: .5rem;
  padding: 5px 9px;
  max-width: 100%;
  border-radius: 12px;
  background: #051837c9;
  color: #fff;
  text-decoration: none;
  line-height: 1.2;
  font-weight: 650;
}
.own-team small { display: block; color: #c5dcf5; font-size: .73rem; font-weight: 450; }
.own-team .team-crest { width: 1.65rem; }
.own-team .agp-icon { width: 1rem; height: 1rem; flex-shrink: 0; }
.own-team:is(:hover, :focus-visible) { color: #fff; background: #285581; outline: 1px solid #fff; }
.room-actions :deep(.room-action) {
  background-color: #285581e6;
  border-color: #cce9ffaa;
}
.room-actions :deep(.arena-menu-trigger) {
  font-size: 22px;
  width: var(--room-height);
  padding: 0;
}
.room-actions :deep(button:is(:hover, :focus-visible, [aria-expanded='true']):not(:disabled)) {
  color: white;
  background-color: #3267a0;
  border-color: #fff;
}
.room-actions :deep(button:focus-visible) { outline: 2px solid white; outline-offset: 3px; }
.room-actions .room-action:disabled { opacity: .7; }
@media (min-width: 1001px) {
  .room-actions { max-width: 19rem; }
}
@media (min-width: 561px) and (max-width: 1000px) {
  .team-room :deep(.lobby-hero-actions) { width: 100%; }
  .room-actions :deep(.arena-menu-trigger) { margin-left: auto; }
}
@media (max-width: 767px) {
  .room-actions { --room-height: 44px; }
}
@media (max-width: 700px) {
  .sticky-teams {
    position: sticky;
    top: var(--docs-sticky-offset, 0px);
    z-index: 5;
    background: var(--agp-bg);
  }
  .sticky-title { display: block; padding-top: .3rem; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .team-room :deep(.lobby-hero-actions) { width: 100%; }
  .room-actions:has(.own-team) { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: .4rem; }
  .room-actions:has(.own-team) .room-status { grid-column: 1 / -1; }
  .own-team { min-width: 0; min-height: 44px; }
  .own-team span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .own-team .team-crest, .own-team svg { flex-shrink: 0; }
}
@media (max-width: 560px) {
  .room-actions :deep(.arena-menu-trigger) { position: absolute; top: .75rem; right: .75rem; }
}
.room-tabs {
  row-gap: 2px;
}
.room-tabs a {
  display: inline-flex;
}
.team-form button {
  max-width: 100%;
  white-space: normal;
}

.team-form {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.team-form input {
  flex: 1 1 220px;
  min-width: 0;
}
.team-form button {
  flex: 0 0 auto;
}
@container team-room (max-width: 520px) {
  .team-form input { flex-basis: 8rem; }
  .team-form > button[type='submit'] { width: 100%; }
}
.free-list {
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 240px), 1fr));
  row-gap: 0;
}
.team-card,
.free-list {
  overflow-wrap: anywhere;
}
.person {
  padding-top: 10px;
  margin-top: 12px;
  border-top: 1px solid #96a2b430;
}
.mine {
  outline: 2px solid #12998c;
}
.mark-status {
  flex: none;
  color: var(--agp-text-muted);
  font-size: .76rem;
  white-space: nowrap;
}
.mark-status::before {
  content: '';
  display: inline-block;
  vertical-align: .1em;
  width: .5em;
  height: .5em;
  border-radius: 50%;
  margin-right: .38em;
  background: currentColor;
}
.mark-status.ok { color: var(--agp-success); }
@media (max-width: 380px) {
  .team-link { grid-template-columns: 2.3rem minmax(0, 1fr); gap: 6px; padding: 9px; }
  .team-headline { flex-wrap: wrap; gap: .12rem .45rem; }
}
.roles {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  background: var(--agp-surface);
  border: 1px solid var(--agp-border);
  border-radius: 10px;
}
.roles button {
  flex: auto;
  background: transparent;
  border: 0;
  border-radius: 7px;
  padding: 6px 15px;
  font-weight: 600;
  color: var(--agp-text-muted);
  min-height: 34px;
}
.roles button:enabled:hover { background: var(--agp-surface-soft); }
.roles button[aria-disabled=true] {
  position: relative;
  cursor: help;
  font-weight: 500;
}
.roles button .agp-icon { width: .95rem; height: .95rem; vertical-align: -.12em; }
.role-tooltip {
  position: absolute;
  z-index: 4;
  bottom: 100%;
  left: 0;
  visibility: hidden;
  width: max-content;
  max-width: min(16rem, 55vw);
  background: #192b47;
  box-shadow: 0 3px 12px #071a3826;
  color: #fff;
  padding: .5rem .7rem;
  font-size: .82rem;
  line-height: 1.45;
  border-radius: .5rem;
  text-align: left;
  overflow-wrap: anywhere;
}
.role-tooltip > span { display: block; }
.roles button:last-child .role-tooltip { left: auto; right: 0; }
.roles button:hover .role-tooltip:not(.dismissed),
.roles:not(:has(button[aria-disabled=true]:hover)) button:focus-visible .role-tooltip:not(.dismissed) {
  visibility: visible;
}
.roles button:disabled:not([aria-pressed='true']) { font-weight: 400; cursor: not-allowed; }
.roles button[aria-pressed='true'] {
  color: var(--agp-primary);
  background: var(--agp-primary-soft);
  box-shadow: inset 0 0 0 1px currentColor;
}
.save-state {
  margin-left: auto;
  font-size: .8rem;
  line-height: 1.35;
  color: var(--agp-text-muted);
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.version-label span + span::before { content: ' · '; }
.publish-short, .reserve-short { display: none; }
.save-state small { display: block; font-size: .75rem; }
.save-state .agp-icon { color: var(--agp-success); width: .95rem; height: .95rem; }
@container team-room (max-width: 900px) {
  .editor-actions { justify-content: flex-end; margin-left: auto; }
}
@container team-room (max-width: 660px) {
  .roles { flex: 1 1 auto; }
  .roles button { min-height: 40px; }
  .editor-actions { width: 100%; }
  .save-state { font-size: .75rem; }
  .editor-toolbar .roles { flex: 1 1 0; min-width: min(100%, 12rem); }
}
@container team-room (max-width: 510px) {
  .editor-toolbar .roles { flex-basis: 100%; }
  .roles button { flex: 1 1 0; }
  .save-state { display: flex; gap: .5rem; margin: 0; }
}
/* Keep the editor controls together above the code, even when the seats wrap. */
.team-room.coding {
  min-height: calc(100dvh - 24px);
  gap: 8px;
}
.coding .room-actions {
  max-width: 100%;
  --room-height: 36px;
  justify-content: flex-end;
  gap: 6px;
}
.coding .room-actions .room-status { flex-basis: auto; }
.coding .own-team { padding-block: 4px; }
.coding .own-team small { display: inline; margin-right: .4rem; }
.coding .room-navigation {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 12px;
  border-bottom: 1px solid var(--agp-border);
}
.coding .room-tabs { border: 0; }
.coding .room-tabs a { padding-block: 10px; }
.seat-progress, .program-picker, .position-choice, .version-info {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: .45rem;
  min-width: 0;
}
.seat-progress { color: var(--agp-text-muted); }
.seat-help {
  display: inline-grid;
  place-items: center;
  min-width: 34px;
  min-height: 34px;
  background: transparent;
  border: none;
  border-radius: 6px;
  color: var(--agp-primary);
}
.seat-help:is(:hover, [aria-expanded=true]) { background: var(--agp-primary-soft); }
.seat-help .agp-icon { width: 18px; height: 18px; }
.position-choice {
  position: relative;
  min-height: 36px;
  padding: .3rem .6rem;
  flex-wrap: nowrap;
  font-size: .86rem;
  border: 1px solid var(--agp-border);
  border-radius: .45rem;
  background: var(--agp-surface);
}
.position-choice:not(:has(:disabled)):hover { background: var(--agp-primary-soft); }
.position-choice:focus-within { outline: 2px solid var(--agp-primary); }
.position-choice svg { transform: rotate(90deg); width: .9rem; }
.position-choice:has(:disabled) svg { visibility: hidden; }
.position-choice select { position: absolute; inset: 0; cursor: pointer; opacity: 0; width: 100%; height: 100%; }
.version-info { gap: .5rem 1rem; color: var(--agp-text-muted); }
.version-info summary { color: var(--agp-primary); }
.queue-requirement { font-size: .8rem; grid-column: 1 / -1; }
.team-room :deep(.compact .room-actions) { max-width: none; }
.team-room :deep(.compact .room-actions:has(.own-team) .room-status) { flex-basis: auto; }
.team-room :deep(.compact .room-status) { flex-basis: auto; }
@media (max-width: 700px) {
  .seat-progress { width: 100%; gap: .25rem; }
  .seat-progress .seat-help { order: 1; }
  .seat-progress .btn { order: 2; margin-left: auto; min-height: 36px; }
  .seat-progress small { font-size: .79rem; }
  .position-choice { min-height: 42px; }
  .version-info, .position-choice { font-size: .8rem; }
  .save-state { text-align: left; margin-left: 0; }
}
.expanded-editor .work { min-height: 10rem; }
.expanded-editor .version-info, .expanded-editor .work > details { display: none; }
.editor-space, .work {
  flex: 1;
  gap: 8px;
}
.editor-toolbar, .editor-actions { gap: 6px; }
.editor-toolbar .roles button { padding: 3px 12px; line-height: 1.25; }
.editor-actions :deep(.btn) { padding-inline: 10px; }
@container team-room (min-width: 791px) and (max-width: 1050px) {
  .editor-actions :deep(.btn) { font-size: .81rem; padding-inline: 7px; }
  .editor-toolbar .roles button { padding-inline: 8px; }
}
@container team-room (min-width: 791px) and (max-width: 900px) {
  .editor-toolbar .version-label span { display: block; }
  .editor-toolbar .version-label span + span::before { content: none; }
}
@container team-room (max-width: 1020px) {
  .coding .room-tabs { gap: 12px; font-size: .85rem; }
}
@container team-room (max-width: 790px) {
  .coding .room-tabs { width: 100%; border-bottom: 1px solid var(--agp-border); }
  .coding .room-navigation { border: none; }
  .coding .room-tabs a { padding-block: 6px; }
  .editor-actions :deep(.check-tools) { display: contents; }
  .editor-actions > .btn { flex: auto; justify-content: center; }
}
@media (max-width: 1150px) {
  .coding :deep(.lobby-hero-actions) { width: auto; }
  .coding .room-mode { padding: 4px 8px; font-size: .78rem; min-height: 32px; }
  .coding .own-team small { display: none; }
}
@media (max-width: 700px) {
  .team-room.coding { min-height: calc(100dvh - 16px); gap: 6px; }
  .coding .room-actions { justify-content: flex-start; }
  .coding :deep(.lobby-hero-actions) { width: 100%; }
  .coding .room-actions .room-action { padding-inline: 8px; }
  .coding .room-actions .room-action, .coding .own-team { font-size: .8rem; }
  .coding .own-team { gap: .25rem; padding: 4px 6px; min-width: 0; }
  .coding .own-team span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .coding .own-team .team-crest { flex-shrink: 0; width: 1.35rem; }
  .coding .room-actions:has(.own-team) { display: flex; flex-wrap: wrap; }
  .coding .room-actions:has(.own-team) .room-status { flex: none; max-width: 100%; }
  .coding .own-team { flex: 1; }
  .coding .room-actions .room-action { flex-shrink: 0; }
  .coding .own-team .agp-icon { display: none; }
  .editor-toolbar .roles button { padding-inline: 4px; }
  .editor-actions :deep(.btn) { min-height: 40px; padding: 4px 7px; font-size: .82rem; }
  .editor-space, .work { gap: 6px; }
}
@container team-room (max-width: 510px) {
  .coding .room-tabs { justify-content: space-between; gap: 4px; padding-inline: 5px; font-size: .8rem; }
  .editor-toolbar .program-picker { gap: 6px; }
  .editor-toolbar:has(.position-choice + .roles) .program-picker { display: contents; }
  .editor-toolbar:has(.position-choice + .roles) .roles { order: 1; width: 100%; }
  .editor-toolbar .editor-actions { order: 2; }
  .editor-toolbar .roles button { overflow-wrap: anywhere; min-width: 4.5rem; }
  .editor-toolbar .save-state {
    flex: 1 1 7rem;
    display: block;
    text-align: right;
    text-wrap: balance;
  }
  .editor-toolbar .position-choice { padding-inline: 8px; gap: 5px; }
  .editor-toolbar:has(.position-choice + .position-choice):has(.editor-focus) {
    display: grid;
    grid-template-columns: minmax(0, auto) minmax(4.5rem, 1fr) 36px;
  }
  .editor-toolbar .program-picker:has(.position-choice + .position-choice) { flex-wrap: nowrap; }
  .editor-toolbar .program-picker:has(.position-choice + .position-choice) .position-choice:first-child { flex: none; }
  .editor-toolbar .position-choice strong { overflow-wrap: anywhere; }
  .editor-toolbar .save-state { min-width: 0; overflow-wrap: anywhere; }
  .editor-toolbar .save-state .btn { padding-inline: 2px; font-size: .75rem; }
  .editor-toolbar .editor-actions { grid-column: 1 / -1; }
  .editor-toolbar:has(.position-choice + .position-choice) .version-label span { display: block; }
  .editor-toolbar:has(.position-choice + .position-choice) .version-label.template span + span { display: none; }
  .editor-toolbar:has(.position-choice + .position-choice) .version-label span + span::before { content: none; }
  .publish-short { display: inline; }
  .publish-label { display: none; }
  .work :deep(.cm-line) {
    /* Make soft wraps distinct from the beginning of a Python line. */
    padding-inline: calc(.75rem + 4ch) .75rem;
    text-indent: -4ch;
  }
  .editor-toolbar .position-choice strong { font-weight: 600; }
  .editor-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: stretch; }
  .editor-actions > :only-child { grid-column: 1 / -1; }
  .editor-actions .publish { grid-column-end: -1; }
}
.seat-count-compact { display: none; }
@container team-room (max-width: 390px) {
  .seat-progress:has(.btn) .seat-count-extra { display: none; }
  .seat-progress:has(.btn) .seat-count-compact { display: inline; }
}
@container team-room (max-width: 334px) {
  .reserve-short { display: inline; }
  .reserve-label { display: none; }
  .editor-toolbar .position-choice { padding-inline: 6px; gap: 3px; }
  .editor-toolbar .position-choice strong { font-size: .75rem; }
  .coding .room-tabs { font-size: .75rem; padding-inline: 2px; }
}
.series-count { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; gap: .25rem; }
.series-jump { display: none; }
@container team-room (max-width: 700px) {
  .series-setup { padding: .8rem !important; }
  .series-count {
    position: sticky;
    top: var(--docs-sticky-offset, 0px);
    z-index: 3;
    background: var(--agp-surface);
    border-bottom: 1px solid var(--agp-border);
    font-size: .86rem;
    min-height: 44px;
  }
  .series-jump { display: inline-flex; align-items: center; min-height: 44px; padding: 0; border: 0; background: none; color: var(--agp-primary); }
}
.lineup-option {
  display: flex;
  align-items: baseline;
  gap: .7rem;
  cursor: pointer;
}
.lineup-option small {
  display: block;
  color: var(--agp-text-muted);
  max-width: 84ch;
  margin-top: .25rem;
}
.work :deep(.agp-code-editor) {
  display: grid;
  grid-template: minmax(0, 1fr) / minmax(0, 1fr);
  flex: 1 0 21rem;
  min-height: 0;
}
.work :deep(.cm-editor) { font-size: 14px; }
@media (max-width: 1000px) {
  .room-actions { justify-content: flex-start; }
}
@container team-room (max-width: 920px) {
  .room-tabs {
    gap: 10px;
    font-size: 0.85rem;
  }
}

.cup-entrants { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr)); gap: .6rem; }
.cup-entrants label, .cup-link {
  display: flex;
  gap: .65rem;
  align-items: center;
  padding: .7rem .85rem;
  border: 1px solid var(--agp-border);
  border-radius: .6rem;
  cursor: pointer;
  overflow-wrap: anywhere;
}
.cup-entrants label:has(:checked), .cup-entrants label:not(.unavailable):hover,
.cup-link:hover, .cup-link:focus-visible { background: var(--agp-surface-soft); border-color: var(--agp-primary); }
.cup-entrants .unavailable { cursor: not-allowed; color: var(--agp-text-muted); }
.cup-entrants input { width: 1.1rem; height: 1.1rem; flex-shrink: 0; accent-color: var(--agp-primary); }
.cup-entrants .team-crest { width: 1.7rem; }
.cup-history { display: grid; gap: .6rem; margin-top: .75rem; min-width: 0; }
.cup-link {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) minmax(auto, 45%) auto;
  gap: .35rem .85rem;
  text-decoration: none;
  color: inherit;
}
.cup-link > svg { color: var(--agp-primary); }
.cup-outcome, .cup-outcome strong { display: inline-flex; gap: .4rem; align-items: center; }
.cup-outcome { flex-wrap: wrap; font-size: .9rem; justify-content: flex-end; }
.cup-outcome .team-crest { width: 1.45rem; }
@media (max-width: 640px) {
  .cup-link { grid-template-columns: auto minmax(0, 1fr) auto; }
  .cup-outcome { grid-column: 2; justify-content: flex-start; }
  .cup-link > svg:last-child { grid-column: 3; grid-row: 1 / 3; }
  .room-tabs { gap: .25rem .65rem; }
}
@media (max-width: 410px) {
  .room-tabs { font-size: .78rem; gap: .2rem .48rem; }
}
</style>
