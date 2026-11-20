@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package com.adaptivemfa.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.adaptivemfa.app.data.LadderChoice
import com.adaptivemfa.app.logic.CHECK_NAME
import com.adaptivemfa.app.logic.LADDER_LEVELS
import com.adaptivemfa.app.logic.extrasFor
import com.adaptivemfa.app.logic.moved
import com.adaptivemfa.app.logic.orderedWays

private val WAYS = listOf(Triple("FACE", "face", "A quick head turn"), Triple("VOICE", "mic", "Read three short sentences"),
    Triple("UEBA", "keyboard", "How you type a short phrase"))
private val LEVEL_SUB = mapOf("LOW" to "Normal payments to people you usually pay", "MEDIUM" to "Something looks a little different",
    "HIGH" to "Something looks quite wrong")

/** The customer's own check ladder (same screen as the web bank's ladder.js): ways, order, and extras per risk level. The bank's own
 *  checks show as locked chips; the customer can only add to them. */
@Composable
fun LadderScreen(vm: AppViewModel, s: Screen.Ladder) {
    val v = s.view
    val enrolled = listOf("FACE", "VOICE", "UEBA").filter(vm::enrolled)
    var ways by remember { mutableStateOf(if (s.signingUp) listOf("FACE") else enrolled.filter { it in v.allowed }) }
    var order by remember { mutableStateOf(orderedWays(v.choice.order, ways)) }
    var extras by remember { mutableStateOf(v.choice.extras) }
    var prefer by remember { mutableStateOf(v.choice.preferBiometric) }
    val shown = orderedWays(order, ways)

    Page {
        if (s.signingUp) { TopBar(label = "Step 1 of 3 · your choice", onBack = { vm.back() }); StepsBar(1, 3) }
        else TopBar(title = "Your extra checks", onBack = { vm.back() })
        H1(if (s.signingUp) "Choose how we check it's you" else "Your extra checks")
        Lede("Pick your ways, the order, and anything extra you want when a payment looks risky.")
        Messages(vm)

        if (s.signingUp) {
            SectionLabel("Ways to confirm it's you")
            val rows = mutableListOf<@Composable () -> Unit>(
                { Item({ Tile("mail") }, "Email code", { SubText("Always on: sent to the email you gave") }, { Chip("On", "ok") }) })
            WAYS.forEach { (f, ic, sub) ->
                rows += {
                    val on = f in ways
                    Item({ Tile(ic, if (on) "brand" else "grey") }, CHECK_NAME.getValue(f), { SubText(sub) }, {
                        SoftBtn(if (on) "On" else "Add") {
                            ways = if (on) ways - f else ways + f
                            extras = extras.mapValues { (_, l) -> l.filter { it in ways } }
                            if (prefer !in ways) prefer = null
                        }
                    })
                }
            }
            ListCard(rows)
        }

        SectionLabel("The order we ask in")
        val orderRows = mutableListOf<@Composable () -> Unit>(
            { Item({ Tile("mail", "grey") }, "1. Code", { SubText("Always first: it is sent as soon as a check starts") }) })
        shown.forEachIndexed { i, f ->
            orderRows += {
                Item({ Tile(WAYS.firstOrNull { it.first == f }?.second ?: "phone", "grey") }, "${i + 2}. ${CHECK_NAME[f] ?: f}", trail = {
                    Row {
                        if (i > 0) IconBtn("up", "Move ${CHECK_NAME[f]} up") { order = moved(shown, i, -1) }
                        if (i < shown.lastIndex) IconBtn("down", "Move ${CHECK_NAME[f]} down") { order = moved(shown, i, 1) }
                    }
                })
            }
        }
        ListCard(orderRows)

        SectionLabel("Extra checks for riskier moments")
        LADDER_LEVELS.forEach { (b, label) ->
            val mine = extrasFor(extras, b)
            val bank = v.bankMinimum[b] ?: emptyList()
            CardBox {
                H3(label); Muted(LEVEL_SUB.getValue(b), small = true)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    bank.forEach { Chip("${CHECK_NAME[it] ?: it} · bank", "brand") }
                }
                val addable = shown.filter { it !in bank }
                if (addable.isEmpty()) Muted("The bank already asks for every way you picked here.", small = true)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    addable.forEach { f ->
                        val on = f in mine
                        val fromBelow = on && f !in (extras[b] ?: emptyList())
                        Toggle("+ ${CHECK_NAME[f]}", on, enabled = !fromBelow && (on || mine.size < v.maxExtrasPerBand)) {
                            val l = extras[b] ?: emptyList()
                            extras = extras + (b to if (f in l) l - f else l + f)
                        }
                    }
                }
            }
        }

        if ("FACE" in ways && "VOICE" in ways) CardBox {
            H3("When either face or voice would do, ask for")
            Segmented(listOf("" to "Bank chooses", "FACE" to "Face", "VOICE" to "Voice"), prefer ?: "") { prefer = it.ifEmpty { null } }
        }
        v.pendingFrom?.let { Note("warn", "shieldClock", "A change that removes a check is waiting to start.") }
        Note("plain", "info", "These only ever add checks. The bank still asks for everything it needs.")
        Btn(if (s.signingUp) "Continue" else "Save", busy = vm.busy, enabled = !s.signingUp || ways.isNotEmpty()) {
            vm.saveLadder(LadderChoice(extras, listOf("OTP") + shown, prefer), ways)
        }
    }
}

@Composable
private fun Toggle(label: String, on: Boolean, enabled: Boolean, onClick: () -> Unit) {
    Text(
        label, Modifier.height(38.dp).clip(RoundedCornerShape(999.dp)).background(if (on) C.ink else C.card)
            .border(BorderStroke(1.5.dp, if (on) C.ink else C.line), RoundedCornerShape(999.dp))
            .clickable(enabled = enabled, role = Role.Checkbox, onClick = onClick).padding(horizontal = 16.dp, vertical = 8.dp),
        color = if (on) C.bg else if (enabled) C.ink else C.muted, fontSize = 14.sp, fontWeight = FontWeight.Bold,
    )
}
