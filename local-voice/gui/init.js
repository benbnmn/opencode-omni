const plugin = require("@opencode/plugin")
const ui = require("@opencode/ui")
const runtime = require("./runtime")

module.exports = plugin.defineWindow((ctx) => {
  const toast = ctx.GetService("Toast")
  const sessions = ctx.GetService("Sessions")
  const composer = ctx.GetService("Composer")
  const processes = ctx.GetService("Process")
  const app = ctx.GetService("App")
  /** @type {ProcessHandle | null} */
  let worker = null
  let owner = ""
  let phase = ""
  let muted = false
  let task = false
  let stopping = false
  let failed = false
  let accepted = false
  let model = runtime.models[0]
  const target = () => {
    const s = sessions.Routed()
    return s ? JSON.stringify([s.serverId, s.directory, s.id]) : ""
  }

  function stop() {
    const p = worker
    if (!p || stopping) return
    stopping = true
    phase = "Beende …"
    toolbar.Refresh()
    if (!p.Write(task ? "finish\n" : "stop\n")) p.Kill()
    else
      setTimeout(() => {
        if (p === worker && p.Running()) p.Kill()
      }, 1800)
  }

  /** @param {boolean} dictate */
  function start(dictate) {
    if (worker) return
    if (app.Platform !== "macos" || !runtime.python) {
      toast.Error("Omni", "Bitte zuerst das Setup auf einem Apple-Silicon-Mac ausführen.")
      return
    }
    owner = target()
    if (!owner || (dictate && !composer.Active())) {
      toast.Info("Bitte zuerst eine Sitzung öffnen.")
      return
    }
    task = dictate
    stopping = muted = accepted = failed = false
    phase = "Lädt …"
    try {
      const p = processes.Spawn({
        program: runtime.python,
        args: ["-I", "-u", runtime.worker, dictate ? "draft" : model],
        keepStdin: true,
        timeout: dictate ? 100 : 370,
        encoding: "utf8",
      })
      worker = p
      toolbar.Refresh()
      p.Output.Connect((channel, line) => {
        if (worker !== p || channel !== "stdout") return
        for (const raw of line.split("\n")) {
          if (!raw.trim()) continue
          try {
            const event = JSON.parse(raw)
            if (event.type === "error") {
              failed = true
              toast.Error("Omni", String(event.value).slice(0, 240))
            } else if (
              event.type === "draft" &&
              task &&
              !accepted &&
              owner &&
              owner === target() &&
              composer.Active()
            ) {
              accepted = true
              const text = String(event.value).trim()
              if (text) {
                composer.InsertText((composer.Text() ? " " : "") + text)
                composer.Focus()
              } else toast.Info("Keine Sprache erkannt.")
            } else if (!stopping && event.type === "status") {
              phase = String(event.value)
              toolbar.Refresh()
            } else if (!stopping && event.type === "mute") {
              muted = event.value === true
              toolbar.Refresh()
            }
          } catch {
            /* Ignore unrelated runtime output. */
          }
        }
      })
      p.Exited.Connect((result) => {
        if (worker !== p) return
        worker = null
        toolbar.Refresh()
        if (!failed && !stopping && result.code !== 0)
          toast.Error("Omni", result.error || "Modellstart fehlgeschlagen. MLX, Modell und Mikrofonzugriff prüfen.")
      })
    } catch (error) {
      worker = null
      toolbar.Refresh()
      toast.Error("Omni", String(error))
    }
  }

  const toggle = () => (worker ? stop() : start(false))
  const mute = () => {
    if (worker && !task && !stopping && !worker.Write(muted ? "resume\n" : "mute\n")) stop()
  }
  const toolbar = ctx.AddSlot({
    id: "omni-toolbar",
    at: "composer.toolbar",
    order: 1000,
    render: (_view, props) => {
      if (!props.sessionId || props.sessionId !== sessions.Routed()?.id) return null
      const children = []
      if (worker) {
        children.push(ui.text(muted ? "Stumm" : phase, { size: 12, color: "text-base" }))
        if (!task)
          children.push(
            ui.button({
              text: muted ? "Fortsetzen" : "Stumm",
              size: "small",
              variant: "ghost",
              onPress: mute,
              disabled: stopping,
            }),
          )
        children.push(
          ui.button({
            text: task ? "Einfügen" : "Beenden",
            size: "small",
            variant: "danger",
            onPress: stop,
            disabled: stopping,
          }),
        )
      } else {
        if (!props.compact) {
          children.push(
            ui.button({
              text: model === "saturn" ? "Saturn DE" : model === "moshika" ? "Moshika" : "Moshiko",
              size: "small",
              variant: "ghost",
              disabled: runtime.models.length < 2,
              onPress: () => {
                model = runtime.models[(runtime.models.indexOf(model) + 1) % runtime.models.length]
                toolbar.Refresh()
              },
            }),
          )
          children.push(ui.button({ text: "Diktat DE", size: "small", variant: "outline", onPress: () => start(true) }))
        }
        children.push(
          ui.iconButton({
            icon: "microphone",
            label: "Omni starten",
            help:
              model === "saturn" ? "Saturn · Deutsch · nur nichtkommerziell" : "Lokales Gespräch starten (Englisch)",
            variant: "ghost",
            onPress: toggle,
          }),
        )
      }
      return ui.row({ key: "omni", gap: 5, align: "center" }, children)
    },
  })
  sessions.RoutedChanged.Connect(() => {
    if (worker && target() !== owner) {
      owner = ""
      stopping = true
      worker.Kill()
    }
    toolbar.Refresh()
  })
  /** @param {string} name @param {string} title @param {()=>void} action */
  function command(name, title, action) {
    ctx.AddCommand({
      id: name,
      title,
      section: "session",
      slash: { name },
      run: () => {
        action()
        return null
      },
    })
  }
  command("omni", "Omni · Gespräch starten oder beenden", toggle)
  command("omni-de", "Omni · Saturn auf Deutsch starten", () => {
    if (worker) return toast.Info("Bitte zuerst das laufende Gespräch beenden.")
    if (!runtime.models.includes("saturn"))
      return toast.Info("Saturn DE ist noch nicht eingerichtet. Bitte Saturn-installieren.command ausführen.")
    model = "saturn"
    start(false)
  })
  command("omni-mute", "Omni · Mikrofon umschalten", mute)
  command("omni-task", "Omni · Deutsch diktieren oder Entwurf einfügen", () => (worker ? stop() : start(true)))
})
