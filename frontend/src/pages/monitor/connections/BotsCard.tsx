/* The Telegram bots card at the top of Connections (agentco/apps/pages/services/bots.py): every bot of the company —
   the main one, the others each answering as one AI staff member, and the seller desk's bot for customers — with who
   answers in it and whether its token is saved (never the token). Those who manage settings add a bot (AddBotSheet,
   a sheet from the bottom) and remove any but the main one, after a question; the seller's bot needs seller.manage. */
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { ConfirmDialog, useOpen } from "../Modal";
import { useMonitor } from "../context";
import { AddBotSheet } from "./AddBotSheet";
import { botTexts } from "./botTexts";
import type { Bot, BotAnswer, BotsInfo } from "./types";

function RemoveBot({ bot, onDone }: { bot: Bot; onDone: () => void }) {
  const { t, lang, server, toast, closeModal } = useMonitor();
  const b = botTexts[lang];
  const open = useOpen();
  return (
    <ConfirmDialog
      title={fill(b.removeTitle, { label: bot.username ? `${bot.label} (@${bot.username})` : bot.label })}
      lead={bot.kind === "seller" ? b.removeSellerLead : b.removeLead}
      go={b.remove}
      tone="danger"
      action={async () => {
        const res = await server.post<BotAnswer>("/api/data/bots/remove", { id: bot.id }, lang);
        if (open.current) closeModal();
        toast(res.message + (res.restarted ? ` ${t.restarted}` : ""));
        onDone();
      }}
    />
  );
}

function BotRow({ bot, removable, onRemove }: { bot: Bot; removable: boolean; onRemove: (bot: Bot) => void }) {
  const { lang } = useMonitor();
  const b = botTexts[lang];
  return (
    <li className={`bot-row k-${bot.kind}`} data-bot={bot.id}>
      <span className="bot-ava"><Icon name="telegram" /></span>
      <div className="bot-who">
        <b>{bot.label}</b>
        <small>
          {bot.username ? (
            <a className="linky" href={`https://t.me/${bot.username}`} target="_blank" rel="noopener noreferrer">@{bot.username}</a>
          ) : <code>{bot.env}</code>}
        </small>
      </div>
      <div className="bot-agent">
        <Icon name="right" className="i sm" />
        <span><b>{bot.agent_name}</b>{bot.department && <small>{bot.department}</small>}</span>
      </div>
      <span className="chips">
        {bot.kind === "main" && <span className="chip admin">{b.main}</span>}
        {bot.access === "owner" && <span className="chip owner">{b.ownerOnly}</span>}
        {bot.kind === "seller" && <span className="chip appr">{b.customers}</span>}
        <span className={bot.set ? "chip ok" : "chip off"}>
          <Icon name={bot.set ? "check" : "alert"} className="i sm" />{bot.set ? b.tokenSet : b.tokenMissing}
        </span>
      </span>
      {removable ? (
        <button type="button" className="btn small bot-remove" data-remove={bot.id}
                aria-label={fill(b.removeAria, { label: bot.label })} title={b.remove} onClick={() => onRemove(bot)}>
          <Icon name="trash" className="i sm" />
        </button>
      ) : <span className="bot-remove-gap" aria-hidden="true" />}
    </li>
  );
}

export function BotsCard({ info, onChanged }: { info: BotsInfo; onChanged: () => void }) {
  const { lang, can, openModal } = useMonitor();
  const b = botTexts[lang];
  const manage = can("settings.manage");
  const missing = info.bots.some((x) => !x.set);
  const removable = (bot: Bot) => manage && bot.kind !== "main" && (bot.kind !== "seller" || can("seller.manage"));
  return (
    <article className={`sys bots-card ${missing || !info.bots.length ? "st-keys" : "st-real"}`} data-id="telegram-bots">
      <header>
        <span className="sys-ico bots-ico"><Icon name="telegram" /></span>
        <div className="sys-name"><b>{b.title}</b><small>{b.sub}</small></div>
        {manage && (
          <button type="button" className="btn small primary" data-bots="add"
                  onClick={() => openModal(<AddBotSheet info={info} onSaved={onChanged} />, { sheet: true })}>
            <Icon name="telegram" className="i sm" />{b.add}
          </button>
        )}
      </header>
      <div className="sys-body">
        {info.bots.length ? (
          <ul className="bot-list">
            {info.bots.map((bot) => (
              <BotRow key={bot.id} bot={bot} removable={removable(bot)}
                      onRemove={(x) => openModal(<RemoveBot bot={x} onDone={onChanged} />)} />
            ))}
          </ul>
        ) : <p className="note">{b.none}</p>}
        <p className="note bot-note"><Icon name="people" className="i sm" /> {b.note}</p>
      </div>
    </article>
  );
}
