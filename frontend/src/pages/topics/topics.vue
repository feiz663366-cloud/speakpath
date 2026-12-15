<script setup lang="ts">
/**
 * 题库 · 按话题族浏览题目与参考答案，供用户自主阅读练习。
 *
 * 为什么需要这一页：只给「开始练习」一个按钮，用户每次都被推一道题，
 * 想练「人物类」就只能碰运气。雅思备考是**有靶子**的——考场上抽到的话题族不由自己决定，
 * 但备考时应该按族扫一遍。所以题库是补「练什么」这个缺口，不是装饰。
 *
 * 数据全部来自 /ielts/topics（2026-12-02 起要求已激活：题库属训练内容，未激活只能看首页）：
 * 让第一次进来的人和审核员都能看到产品里有什么内容，
 * 否则会被判「功能不完整」驳回。
 */
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'
import AppBottomNav from '../../components/app-bottom-nav/app-bottom-nav.vue'
import { ieltsApi, type DimensionKey, type IeltsMode, type TopicCard, type TopicFamily } from '../../services/ielts-api'
import { detectOpenMode, isOpenMode } from '../../services/open-mode'

const DIMENSION_LABEL: Record<DimensionKey, string> = {
  fc: '流利连贯',
  lr: '词汇',
  gra: '语法',
}

const loading = ref(true)
const errorText = ref('')
const families = ref<TopicFamily[]>([])
const selectedPart = ref<1 | 2 | 3 | 'favorites'>(2)
const searchText = ref('')
const favoriteKeys = ref(new Set<string>())
/** 开放模式不保存收藏，隐藏收藏页签与星标 */
const openMode = ref(isOpenMode())
// 当前会员能练哪些 Part（'p1' | 'p2' | 'p3'）。后端不下发时按全量处理，兼容旧版。
const scope = ref<string[]>(['p1', 'p2', 'p3'])
const allTabs: { key: 1 | 2 | 3 | 'favorites'; label: string }[] = [
  { key: 1, label: 'Part 1' }, { key: 2, label: 'Part 2' }, { key: 3, label: 'Part 3' }, { key: 'favorites', label: '收藏' },
]
const partTabs = computed(() => allTabs.filter((tab) => !(openMode.value && tab.key === 'favorites')))

const visibleFamilies = computed(() => {
  const query = searchText.value.trim().toLowerCase()
  return families.value.map((family) => {
    const cards = selectedPart.value === 'favorites'
      ? ([1, 2, 3] as const).flatMap((part) => {
          const mode = `drill_p${part}` as IeltsMode
          return (part === 1 ? family.part1 : part === 2 ? family.part2 : family.part3 || [])
            .filter((card) => favoriteKeys.value.has(`${mode}:${card.id}`))
        })
      : selectedPart.value === 1 ? family.part1 || []
        : selectedPart.value === 2 ? family.part2 : family.part3 || []
    return {
      ...family,
      cards: cards.filter((card) => !query || `${family.name_cn} ${family.name_en} ${card.title} ${card.question_text || ''}`.toLowerCase().includes(query)),
    }
  }).filter((family) => family.cards.length)
})

const load = async () => {
  loading.value = true
  errorText.value = ''
  try {
    openMode.value = await detectOpenMode()
    const data = await ieltsApi.topics()
    families.value = data.families || []
    scope.value = data.scope ?? ['p1', 'p2', 'p3']
    if (!openMode.value) {
      try {
        const saved = await ieltsApi.favorites()
        favoriteKeys.value = new Set(saved.items.map((item) => `${item.mode}:${item.script_id}`))
      } catch {
        favoriteKeys.value = new Set()
      }
    }
  } catch (error) {
    errorText.value = (error as Error).message || '题库加载失败，请检查网络'
    families.value = []
  } finally {
    loading.value = false
  }
}

const toggleFavorite = async (mode: IeltsMode, card: TopicCard) => {
  if (openMode.value) return
  const key = `${mode}:${card.id}`
  const next = !favoriteKeys.value.has(key)
  try {
    await ieltsApi.setFavorite(mode, card.id, next)
    const updated = new Set(favoriteKeys.value)
    if (next) updated.add(key)
    else updated.delete(key)
    favoriteKeys.value = updated
  } catch (error) {
    uni.showToast({ title: (error as Error).message || '收藏操作失败', icon: 'none' })
  }
}

const modeForCard = (card: TopicCard): IeltsMode => {
  if (selectedPart.value !== 'favorites') return `drill_p${selectedPart.value}` as IeltsMode
  return ([...favoriteKeys.value].find((key) => key.endsWith(`:${card.id}`))?.split(':')[0] || 'drill_p2') as IeltsMode
}

const isFavorite = (card: TopicCard) => favoriteKeys.value.has(`${modeForCard(card)}:${card.id}`)

const questionsFor = (card: TopicCard) => card.questions?.length
  ? card.questions
  : card.question_text ? [card.question_text] : []

/**
 * 展开状态。
 *
 * 原来所有题目和答案直接铺在页面上：Part 2 一共 166 张卡、每张带 200 多词范文，
 * 一屏放不下两张，用户既找不到题、也没法「点进某一张看」——卡片看着像可点的，点了却没反应。
 * 改成默认收起、点卡片展开：列表先给标题和题量，想看答案再点开。
 */
const openIds = ref(new Set<string>())

const isOpen = (card: TopicCard) => openIds.value.has(card.id)

const partOf = (part: number) => `p${part}`

/** Tab 级别的锁定：整块没买（收藏页不算） */
const isPartLocked = (part: number | 'favorites') =>
  part !== 'favorites' && !scope.value.includes(partOf(part))

/** 单张卡的锁定：按卡片所属 mode 判断（收藏页里混着各 Part） */
const isCardLocked = (card: TopicCard) => {
  const mode = modeForCard(card)
  return !scope.value.includes(mode.replace('drill_', ''))
}

/** 未解锁时给「去激活」引导，而不是直接报错——站内不出现购买/价格字样 */
const promptUnlock = (partLabel: string) => {
  uni.showModal({
    title: `${partLabel} 未解锁`,
    content: `当前会员范围不含 ${partLabel}。未解锁的部分仍可浏览题目，激活后可练习与评分。`,
    confirmText: '去激活',
    cancelText: '知道了',
    success: (res) => {
      if (res.confirm) uni.navigateTo({ url: '/pages/activate/activate' })
    },
  })
}

const toggleOpen = (card: TopicCard) => {
  const next = new Set(openIds.value)
  if (next.has(card.id)) next.delete(card.id)
  else next.add(card.id)
  openIds.value = next
}

/**
 * 打开单题页。
 *
 * Part 1 / Part 3 一道话题下挂 3-4 道题，Part 2 一张卡就是一道题。
 * 一律压栈进 `topic-detail`，题库页本身不销毁——返回时展开状态和滚动位置原样还在。
 * 数据放 storage 而不是二次请求：/topics 一次返回 1127 条，为看一道题再拉一遍不划算。
 */
const openDetail = (family: TopicFamily, card: TopicCard, index: number) => {
  const mode = modeForCard(card)
  if (!scope.value.includes(mode.replace('drill_', ''))) {
    promptUnlock(`Part ${mode.slice(-1)}`)
    return
  }
  const part = Number(mode.slice(-1)) as 1 | 2 | 3
  uni.setStorageSync('topicDetail', {
    part,
    familyName: family.name_cn,
    familyEn: family.name_en,
    card,
    index,
  })
  uni.navigateTo({ url: `/pages/topic-detail/topic-detail?part=${part}&index=${index}` })
}

/** Part 2 一张卡就是一道题，点了直接进详情；其余先展开题目列表。 */
const onCardTap = (family: TopicFamily, card: TopicCard) => {
  if (modeForCard(card) === 'drill_p2') openDetail(family, card, 0)
  else toggleOpen(card)
}

/** 当前筛选结果里的全部卡片，用于「全部展开 / 全部收起」。 */
const allCards = computed(() => visibleFamilies.value.flatMap((family) => family.cards))
const allOpen = computed(() => allCards.value.length > 0 && allCards.value.every((card) => isOpen(card)))

const toggleAll = () => {
  openIds.value = allOpen.value ? new Set() : new Set(allCards.value.map((card) => card.id))
}

/** 收起状态下的一行副标题：P2 说明是范文，P1/P3 给题量。 */
const cardMeta = (card: TopicCard) => {
  if (isCardLocked(card)) return '未解锁 · 激活后可练习'
  if (modeForCard(card) === 'drill_p2') return 'PART 2 · 点开看范文'
  const n = questionsFor(card).length
  return n ? `${n} 道题` : '暂无题目'
}

const retry = () => void load()

let loadedOnce = false
onShow(async () => {
  if (!(await guardEntry())) return
  // 从单题页返回时不要再拉一遍：重渲染会丢掉展开状态和滚动位置
  if (loadedOnce) return
  loadedOnce = true
  void load()
})
</script>

<template>
  <view class="topics">
    <view class="intro">
      <text class="intro__label">IELTS SPEAKING QUESTION BANK</text>
      <text class="intro__title">题库</text>
      <text class="intro__body">查看题目和参考答案。可以先自己组织表达，再对照答案学习；本页不需要录音或参加模拟考试。</text>
    </view>

    <view class="part-tabs">
      <text v-for="tab in partTabs" :key="String(tab.key)" class="part-tab"
        :class="{ 'part-tab--active': selectedPart === tab.key, 'part-tab--locked': isPartLocked(tab.key) }"
        @click="selectedPart = tab.key">{{ tab.label }}</text>
    </view>
    <input v-model="searchText" class="search" placeholder="搜索题目或话题" confirm-type="search" />
    <view v-if="!loading && !errorText && allCards.length" class="toolbar">
      <text class="toolbar__count">共 {{ allCards.length }} 张，点卡片展开</text>
      <text class="toolbar__action" @click="toggleAll">{{ allOpen ? '全部收起' : '全部展开' }}</text>
    </view>
    <view v-if="loading" class="state">
      <text class="state__text">正在加载题库…</text>
    </view>

    <view v-else-if="errorText" class="state">
      <text class="state__text">{{ errorText }}</text>
      <view class="state__action" hover-class="state__action--pressed" @click="retry">
        <text class="state__link">重试</text>
      </view>
    </view>

    <view v-else-if="!families.length" class="state">
      <text class="state__text">题库暂时为空。</text>
    </view>

    <template v-else>
      <view v-for="family in visibleFamilies" :key="family.key" class="group">
        <view class="group__head">
          <text class="group__cn">{{ family.name_cn }}</text>
          <text class="group__en">{{ family.name_en }}</text>
        </view>

        <view
          v-for="card in family.cards"
          :key="card.id"
          class="card"
          :class="{ 'card--open': isOpen(card), 'card--locked': isCardLocked(card) }"
        >
          <view class="card__head" hover-class="card__head--pressed" @click="onCardTap(family, card)">
            <view class="card__head-main">
              <text class="card__title">{{ card.title }}</text>
              <text class="card__meta">{{ cardMeta(card) }}</text>
            </view>
            <text v-if="!openMode" class="card__favorite" @click.stop="toggleFavorite(modeForCard(card), card)">{{ isFavorite(card) ? '已收藏' : '收藏' }}</text>
            <view v-if="modeForCard(card) !== 'drill_p2'" class="chev" :class="{ 'chev--open': isOpen(card) }">
              <view class="chev__bar" />
              <view class="chev__head" />
            </view>
          </view>
          <view v-if="isOpen(card)" class="card__questions">
            <view
              v-for="(question, index) in questionsFor(card)"
              :key="`${card.id}-${index}`"
              class="q-row"
              hover-class="q-row--pressed"
              @click="openDetail(family, card, index)"
            >
              <text class="q-row__text">{{ index + 1 }}. {{ question }}</text>
              <view class="chev chev--sm">
                <view class="chev__bar" />
                <view class="chev__head" />
              </view>
            </view>
            <text v-if="!questionsFor(card).length" class="q-row__empty">暂无题目内容</text>
          </view>
          <view v-if="isOpen(card) && card.challenge?.length" class="card__foot">
            <view class="tags">
              <text v-for="tag in card.challenge" :key="tag" class="tag">
                {{ DIMENSION_LABEL[tag] }}
              </text>
            </view>
          </view>
        </view>
      </view>
    </template>

    <view v-if="!visibleFamilies.length && !loading" class="state"><text class="state__text">没有找到匹配的题目。</text></view>
    <text class="foot">参考答案仅供学习表达思路，不是唯一答案，也不代表官方雅思成绩。</text>
    <app-bottom-nav active="topics" />
  </view>
</template>

<style lang="scss" scoped>
.topics {
  @include page-shell;
  padding: $page-top $page-x calc(150rpx + env(safe-area-inset-bottom));
}

/* ---- 页头 ---- */
.intro {
  display: block;
  margin-bottom: $sp-6;
}

.intro__label {
  display: block;
  @include label;
}

.intro__title {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  letter-spacing: $ls-wide;
  color: $ink-900;
}

.intro__body {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

.part-tabs { display: flex; gap: $sp-2; margin-bottom: $sp-4; }
.part-tab { flex: 1; padding: $sp-3 0; text-align: center; border-radius: $r-1; background: $paper-100; color: $ink-600; font-size: $fs-caption; }
.part-tab--active { background: $cover-blue; color: $paper-000; }
/* 未解锁：能点开看题目，但灰一档，视觉上先说明「这块你没买」 */
.part-tab--locked { color: $cover-text-3; background: $paper-050; }
.part-tab--locked.part-tab--active { background: $cover-text-3; color: $paper-000; }
.search { box-sizing: border-box; width: 100%; margin-bottom: $sp-3; padding: $sp-3 $sp-4; border: 1rpx solid $paper-300; border-radius: $r-1; background: $paper-000; font-size: $fs-body-sm; }

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: $sp-3;
}

.toolbar__count { font-size: $fs-caption; color: $cover-text-3; }

.toolbar__action { font-size: $fs-caption; font-weight: $fw-semibold; color: $cover-blue; }

/* ---- 状态位 ---- */
.state {
  display: block;
  padding: $sp-7 $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.state__text {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

.state__action {
  margin-top: $sp-4;
}

.state__link {
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-semibold;
  color: $ink-900;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.state__action--pressed {
  opacity: 0.6;
}

/* ---- 话题族 ---- */
.group {
  display: block;
  margin-bottom: $sp-7;
}

.group__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: $sp-3;
}

.group__cn {
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.group__en {
  @include meta;
}

/* ---- 题卡 ---- */
/* 未解锁的卡：淡灰底 + 灰标题，点进去弹「去激活」 */
.card--locked {
  background: $paper-050;
}

.card--locked .card__title {
  color: $cover-text-2;
}

.card {
  display: block;
  margin-bottom: $sp-4;
  padding: $sp-4 $sp-5;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

/* 整行可点：标题 + 副标题 + 收藏 + 箭头 */
.card__head {
  display: flex;
  align-items: center;
  padding: $sp-1 0;
}

.card__head--pressed {
  opacity: 0.6;
}

.card__head-main {
  flex: 1;
  min-width: 0;
}

.card__title {
  display: block;
  font-family: $font-en;
  font-size: $fs-body-sm;
  font-weight: $fw-medium;
  line-height: $lh-tight;
  color: $ink-900;
}

.card__meta {
  display: block;
  margin-top: 6rpx;
  font-size: $fs-caption;
  color: $cover-text-3;
}

.card__favorite {
  flex-shrink: 0;
  margin-left: $sp-3;
  color: $cover-blue;
  font-size: $fs-caption;
}

/* 展开箭头：一根横杠 + 一个只留上/右边框的方块转 45°，与首页同一套画法（不用伪元素） */
.chev {
  flex-shrink: 0;
  position: relative;
  width: 22rpx;
  height: 14rpx;
  margin-left: $sp-3;
  color: $cover-text-3;
  transition: transform 0.18s ease;
}

.chev--open {
  transform: rotate(90deg);
}

.chev__bar {
  position: absolute;
  left: 0;
  top: 50%;
  width: 19rpx;
  height: 2.8rpx;
  margin-top: -1.4rpx;
  border-radius: 2rpx;
  background: currentColor;
}

.chev__head {
  position: absolute;
  right: 0;
  top: 50%;
  width: 9rpx;
  height: 9rpx;
  margin-top: -4.5rpx;
  border-top: 2.8rpx solid currentColor;
  border-right: 2.8rpx solid currentColor;
  border-radius: 1rpx;
  transform: rotate(45deg);
}

/* 展开后的题目列表：一行一道题，点了进单题页（答案不在这里预览） */
.card__questions {
  padding-top: $sp-2;
}

.q-row {
  display: flex;
  align-items: center;
  padding: $sp-4 0;
  border-top: 1rpx solid $paper-100;
}

.q-row--pressed {
  opacity: 0.55;
}

.q-row__text {
  flex: 1;
  min-width: 0;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-tight;
  color: $ink-900;
}

.q-row__empty {
  display: block;
  padding: $sp-3 0;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  color: $cover-text-3;
}

.chev--sm {
  width: 18rpx;
  height: 12rpx;
  margin-left: $sp-4;
}

.chev--sm .chev__bar {
  width: 15rpx;
}

.chev--sm .chev__head {
  width: 8rpx;
  height: 8rpx;
  margin-top: -4rpx;
}

.card__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: $sp-4;
}

.tags {
  display: flex;
  flex-wrap: wrap;
}

.tag {
  margin-right: $sp-2;
  padding: 4rpx 12rpx;
  background: $paper-100;
  border-radius: $r-1;
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-600;
}

/* ---- 页脚 ---- */
.foot {
  display: block;
  margin-top: $sp-8;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-500;
}
</style>
