<script setup lang="ts">
/**
 * 场景词汇 · 按「场景 → 小节」浏览，可搜英文，也可搜中文。
 *
 * 为什么单独做一页：Part 1/2 里最常卡住的地方不是语法，是「租房怎么说」「图书馆怎么说」
 * 这类场景词。题库给的是题目，词汇给的是砖头，两件事不在一页里解决。
 *
 * 数据来自题库导入的《雅思听力场景词汇》（856 条，按 PDF 版面还原，分组经测试锁定）。
 * 这份词是听力场景词，但口语 Part 1/2 的描述同样吃这套词——场景是一样的场景。
 */
import { computed, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'
import { ieltsApi, type VocabScene } from '../../services/ielts-api'

const loading = ref(true)
const errorText = ref('')
const scenes = ref<VocabScene[]>([])
const total = ref(0)
const activeScene = ref('')
const keyword = ref('')

const currentScene = computed(
  () => scenes.value.find((s) => s.key === activeScene.value) || scenes.value[0],
)

/** 搜索时跨场景搜——用户想找的是词，不是「哪个场景里的词」 */
const searching = computed(() => keyword.value.trim().length > 0)

const match = (en: string, zh: string) => {
  const k = keyword.value.trim().toLowerCase()
  if (!k) return true
  return en.toLowerCase().includes(k) || zh.includes(k)
}

const visibleThemes = computed(() => {
  const source = searching.value ? scenes.value : currentScene.value ? [currentScene.value] : []
  return source
    .map((scene) => ({
      ...scene,
      themes: scene.themes
        .map((theme) => ({ ...theme, items: theme.items.filter((i) => match(i.en, i.zh)) }))
        .filter((theme) => theme.items.length > 0),
    }))
    .filter((scene) => scene.themes.length > 0)
})

const hitCount = computed(() =>
  visibleThemes.value.reduce(
    (sum, scene) => sum + scene.themes.reduce((n, theme) => n + theme.items.length, 0),
    0,
  ),
)

const load = async () => {
  loading.value = true
  errorText.value = ''
  try {
    const data = await ieltsApi.vocab()
    scenes.value = data.scenes || []
    total.value = data.total || 0
    if (!activeScene.value && scenes.value.length) activeScene.value = scenes.value[0].key
  } catch (error) {
    errorText.value = (error as Error).message || '词汇加载失败，请检查网络'
    scenes.value = []
  } finally {
    loading.value = false
  }
}

const pickScene = (key: string) => {
  activeScene.value = key
  keyword.value = ''
}

const retry = () => void load()

onLoad(async () => {
  if (!(await guardEntry())) return
  void load()
})
</script>

<template>
  <view class="vocab">
    <view class="intro">
      <text class="intro__label">SCENE VOCABULARY</text>
      <text class="intro__title">场景词汇</text>
      <text class="intro__body">
        共 {{ total || '—' }} 条，按场景分组。Part 1 描述住处、出行、校园时直接用得上。
      </text>
    </view>

    <view class="search">
      <input
        v-model="keyword"
        class="search__input"
        type="text"
        confirm-type="search"
        placeholder="搜英文或中文，例如 rent / 押金"
        placeholder-class="search__ph"
      />
      <text v-if="searching" class="search__clear" @click="keyword = ''">清空</text>
    </view>

    <scroll-view v-if="!searching && scenes.length" class="tabs" scroll-x>
      <view
        v-for="scene in scenes"
        :key="scene.key"
        class="tab"
        :class="{ 'tab--on': scene.key === activeScene }"
        @click="pickScene(scene.key)"
      >
        <text class="tab__cn">{{ scene.name_cn }}</text>
      </view>
    </scroll-view>

    <view v-if="loading" class="state">
      <text class="state__text">正在加载词汇…</text>
    </view>

    <view v-else-if="errorText" class="state">
      <text class="state__text">{{ errorText }}</text>
      <view class="state__action" hover-class="state__action--pressed" @click="retry">
        <text class="state__link">重试</text>
      </view>
    </view>

    <view v-else-if="searching && !hitCount" class="state">
      <text class="state__text">没有匹配的词。换个说法试试，比如「租」或「rent」。</text>
    </view>

    <template v-else>
      <text v-if="searching" class="hint">在全部 {{ total }} 条里找到 {{ hitCount }} 条</text>

      <view v-for="scene in visibleThemes" :key="scene.key" class="scene">
        <text v-if="searching" class="scene__name">{{ scene.name_cn }}</text>
        <view v-for="theme in scene.themes" :key="theme.key" class="group">
          <view class="group__head">
            <text class="group__cn">{{ theme.name_cn || theme.name_en }}</text>
            <text class="group__en">{{ theme.name_en }}</text>
            <text class="group__count">{{ theme.items.length }}</text>
          </view>
          <view v-for="(item, i) in theme.items" :key="i" class="row">
            <text class="row__en">{{ item.en }}</text>
            <text class="row__zh">{{ item.zh }}</text>
          </view>
        </view>
      </view>
    </template>

    <text class="foot">词条来自雅思听力场景词库，分组按原书场景整理。</text>
  </view>
</template>

<style lang="scss" scoped>
.vocab {
  @include page-shell;
  padding: $page-top $page-x 120rpx;
}

.intro {
  display: block;
  margin-bottom: $sp-5;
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
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

/* ---- 搜索 ---- */
.search {
  display: flex;
  align-items: center;
  height: 88rpx;
  padding: 0 $sp-4;
  margin-bottom: $sp-4;
  background: $paper-000;
  border-radius: $r-2;
  box-shadow: $shadow-card;
}

.search__input {
  flex: 1;
  font-size: $fs-body-sm;
  color: $ink-900;
}

.search__ph {
  color: $ink-500;
}

.search__clear {
  margin-left: $sp-3;
  font-size: $fs-caption;
  color: $accent-700;
}

/* ---- 场景切换 ---- */
.tabs {
  display: flex;
  white-space: nowrap;
  margin-bottom: $sp-5;
}

.tab {
  display: inline-block;
  padding: $sp-2 $sp-4;
  margin-right: $sp-2;
  background: $paper-000;
  border: 1rpx solid $paper-300;
  border-radius: $r-full;
}

.tab--on {
  background: $ink-900;
  border-color: $ink-900;
}

.tab__cn {
  font-size: $fs-caption;
  color: $ink-700;
}

.tab--on .tab__cn {
  color: $paper-050;
}

/* ---- 分组 ---- */
.scene {
  display: block;
  margin-bottom: $sp-5;
}

.scene__name {
  display: block;
  margin-bottom: $sp-3;
  @include label;
}

.group {
  margin-bottom: $sp-5;
  padding: $sp-5;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.group__head {
  display: flex;
  align-items: baseline;
  margin-bottom: $sp-3;
}

.group__cn {
  font-size: $fs-body-sm;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.group__en {
  margin-left: $sp-2;
  font-family: $font-en;
  font-size: $fs-caption;
  color: $ink-500;
}

.group__count {
  margin-left: auto;
  @include meta;
}

.row {
  display: flex;
  align-items: flex-start;
  padding: $sp-2 0;
  border-top: 1rpx solid $paper-200;
}

.row__en {
  flex: 1;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-tight;
  color: $ink-900;
}

.row__zh {
  flex-shrink: 0;
  max-width: 46%;
  margin-left: $sp-3;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-600;
}

/* ---- 状态 ---- */
.state {
  padding: $sp-8 $sp-4;
  text-align: center;
}

.state__text {
  display: block;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

.state__action {
  margin-top: $sp-4;
}

.state__link {
  font-size: $fs-body-sm;
  color: $accent-700;
}

.state__action--pressed {
  opacity: 0.7;
}

.hint {
  display: block;
  margin-bottom: $sp-4;
  @include meta;
}

.foot {
  display: block;
  margin-top: $sp-6;
  font-size: $fs-caption;
  line-height: $lh-body;
  color: $ink-500;
}
</style>
