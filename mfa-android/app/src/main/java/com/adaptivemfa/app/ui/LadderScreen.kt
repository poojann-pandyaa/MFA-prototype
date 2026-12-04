@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package com.adaptivemfa.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.zIndex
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
 *  checks show as locked chips; the customer can only add to them. The order is changed by dragging a row by its handle; the extras
 *  are picked (several at once) from what a level doesn't ask yet and added with one press, each added one with a cross to take off. */
@Composable
fun LadderScreen(vm: AppViewModel, s: Screen.Ladder) {
    val v = s.view
    val enrolled = listOf("FACE", "VOICE", "UEBA").filter(vm::enrolled)
    var ways by remember { mutableStateOf(if (s.signingUp) listOf("FACE") else enrolled.filter { it in v.allowed }) }
    var order by remember { mutableStateOf(orderedWays(v.choice.order, ways)) }
    var extras by remember { mutableStateOf(v.choice.extras) }
    var prefer by remember { mutableStateOf(v.choice.preferBiometric) }
    var pick by remember { mutableStateOf<Map<String, Set<String>>>(emptyMap()) }   // ticked, not yet added, per level
    val shown = orderedWays(order, ways)

    // the risk section only lists what is switched On above: the code, the phone's own lock, and the ways picked
    val shownBank = shown.toSet() + setOf("OTP", "DEVICE")

    // the row being dragged, how far it has been pulled from where it sits, and how tall one row is
    var dragWay by remember { mutableStateOf<String?>(null) }
    var dragDy by remember { mutableFloatStateOf(0f) }
    var rowH by remember { mutableFloatStateOf(0f) }
    val haptic = LocalHapticFeedback.current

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
        if (shown.size > 1) Muted("Hold the handle on the right and drag a check up or down.", small = true)
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(C.card).padding(horizontal = 16.dp, vertical = 4.dp)) {
            Item({ Tile("mail", "grey") }, "1. Code", { SubText("Always first: it is sent as soon as a check starts") })
            shown.forEachIndexed { i, f ->
                key(f) {   // keyed, so a row keeps its drag while it changes place
                    val lifted = dragWay == f
                    val name = CHECK_NAME[f] ?: f
                    Column(
                        Modifier.zIndex(if (lifted) 1f else 0f).graphicsLayer { translationY = if (lifted) dragDy else 0f }
                            .onGloballyPositioned { rowH = it.size.height.toFloat() }
                            .background(if (lifted) C.brandSoft else C.card)
                            .semantics {
                                customActions = buildList {
                                    if (i > 0) add(CustomAccessibilityAction("Move $name up") { order = moved(shown, i, -1); true })
                                    if (i < shown.lastIndex) add(CustomAccessibilityAction("Move $name down") { order = moved(shown, i, 1); true })
                                }
                            },
                    ) {
                        Box(Modifier.fillMaxWidth().height(1.dp).background(C.lineSoft))
                        Item({ Tile(WAYS.firstOrNull { it.first == f }?.second ?: "phone", "grey") }, "${i + 2}. $name", trail = {
                            if (shown.size > 1) Box(
                                Modifier.size(44.dp).pointerInput(f) {
                                    detectDragGestures(
                                        onDragStart = { dragWay = f; dragDy = 0f; haptic.performHapticFeedback(HapticFeedbackType.LongPress) },
                                        onDrag = { change, amount ->
                                            change.consume()
                                            dragDy += amount.y
                                            // past half a row: swap with the neighbour and carry on from there
                                            val cur = orderedWays(order, ways)
                                            val at = cur.indexOf(f)
                                            if (rowH > 0f && dragDy > rowH / 2 && at < cur.lastIndex) { order = moved(cur, at, 1); dragDy -= rowH }
                                            else if (rowH > 0f && dragDy < -rowH / 2 && at > 0) { order = moved(cur, at, -1); dragDy += rowH }
                                        },
                                        onDragEnd = { dragWay = null; dragDy = 0f },
                                        onDragCancel = { dragWay = null; dragDy = 0f },
                                    )
                                },
                                contentAlignment = Alignment.Center,
                            ) { Ic("grip", C.muted, 24.dp, "Drag to move $name") }
                        })
                    }
                }
            }
        }

        SectionLabel("Extra checks for riskier moments")
        LADDER_LEVELS.forEach { (b, label) ->
            val mine = extrasFor(extras, b)
            val own = extras[b].orEmpty()
            val bank = v.bankMinimum[b].orEmpty()
            val addable = shown.filter { it !in bank && it !in mine }       // what this moment doesn't ask yet
            val chosen = pick[b].orEmpty().filter { it in addable }.toSet()
            val room = v.maxExtrasPerBand - mine.size
            CardBox {
                H3(label); Muted(LEVEL_SUB.getValue(b), small = true)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                    bank.filter { it in shownBank }.forEach { Chip("${CHECK_NAME[it] ?: it} · bank", "brand") }
                    mine.forEach { f ->
                        if (f in own) AddedChip(CHECK_NAME[f] ?: f) { extras = extras + (b to (own - f)) }
                        else Chip("${CHECK_NAME[f] ?: f} · from a lower moment")
                    }
                }
                val unseen = bank.count { it !in shownBank }
                if (unseen > 0) Muted("+ $unseen more the bank asks for, which you haven't turned on above.", small = true)
                when {
                    addable.isEmpty() -> Muted(if (shown.isEmpty()) "Pick a way above first." else "Everything you picked is already asked here.", small = true)
                    room <= 0 -> Muted("You've added the most you can here (${v.maxExtrasPerBand}). Take one off to add another.", small = true)
                    else -> {
                        Muted("Not added yet. Tick the ones you want, up to $room more.", small = true)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            addable.forEach { f ->
                                val on = f in chosen
                                SelectChip(CHECK_NAME[f] ?: f, on) {
                                    pick = pick + (b to if (on) chosen - f else if (chosen.size < room) chosen + f else chosen)
                                }
                            }
                        }
                        if (chosen.isNotEmpty()) SoftBtn(if (chosen.size == 1) "Add 1 check" else "Add ${chosen.size} checks") {
                            extras = extras + (b to (own + shown.filter { it in chosen }))
                            pick = pick - b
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

/** A check that can be ticked (several at once) before being added to a moment. */
@Composable
private fun SelectChip(label: String, on: Boolean, onClick: () -> Unit) {
    val shape = RoundedCornerShape(999.dp)
    Row(
        Modifier.height(38.dp).clip(shape).background(if (on) C.ink else C.card).border(BorderStroke(1.5.dp, if (on) C.ink else C.line), shape)
            .clickable(role = Role.Checkbox, onClick = onClick).padding(horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        if (on) Ic("check", C.bg, 16.dp)
        Text(label, color = if (on) C.bg else C.ink, fontSize = 14.sp, fontWeight = FontWeight.Bold)
    }
}

/** A check the customer has added to a moment, with a cross to take it off again. */
@Composable
private fun AddedChip(label: String, onRemove: () -> Unit) {
    val shape = RoundedCornerShape(999.dp)
    Row(
        Modifier.height(34.dp).clip(shape).background(C.brandSoft).padding(start = 12.dp, end = 3.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Text(label, color = C.brand, fontSize = 14.sp, fontWeight = FontWeight.Bold)
        Box(Modifier.size(30.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onRemove), contentAlignment = Alignment.Center) {
            Ic("close", C.brand, 14.dp, "Take $label off")
        }
    }
}
