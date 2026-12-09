"use client"
import { HomeHero } from "@/components/site/home-hero"
import { HomeQuiz } from "@/components/site/home-quiz"
import { HomeSandbox } from "@/components/site/home-sandbox"
import { HomeSteps, HomeComputes, HomeRecords } from "@/components/site/home-blocks"
import { HomeFork } from "@/components/site/home-fork"
import { HomeAudience, HomeData, HomeFinal } from "@/components/site/home-more"

/** Главная страница: первый экран с примером паспорта идеи, тест калибровки, песочница и семь разделов. */
export function HomeContent() {
  return (
    <>
      <HomeHero />
      <HomeQuiz />
      <HomeSandbox />
      <HomeSteps />
      <HomeFork />
      <HomeComputes />
      <HomeRecords />
      <HomeAudience />
      <HomeData />
      <HomeFinal />
      <div style={{ height: 72 }} />
    </>
  )
}
