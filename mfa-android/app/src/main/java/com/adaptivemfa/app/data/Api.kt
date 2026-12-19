package com.adaptivemfa.app.data

import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException

// ---------------------------------------------------------------- shared plumbing

private fun call(http: Http, method: String, url: String, body: JSONObject? = null, token: String? = null): JSONObject {
    val headers = mutableMapOf("Accept" to "application/json")
    token?.let { headers["Authorization"] = "Bearer $it" }
    if (body != null) headers["Content-Type"] = "application/json"
    val result = try {
        http.request(method, url, headers, body?.toString())
    } catch (e: java.net.SocketTimeoutException) {
        // it answered the connection but not the request: slow, not missing
        throw ApiException(0, "${url.substringAfter("://").substringBefore('/')} is taking too long to answer. Nothing was changed on your side; please try again.")
    } catch (e: IOException) {
        throw ApiException(0, "Cannot reach ${url.substringAfter("://").substringBefore('/')}. Is it running, and is the address right (Settings)?")
    }
    if (result.status !in 200..299) throw parseError(result.status, result.body)
    return if (result.body.isBlank()) JSONObject() else JSONObject(result.body)
}

// ---------------------------------------------------------------- bank (the demo bank's own JSON API)

data class Payee(val ref: String, val display: String, val initials: String)
data class Biller(val ref: String, val display: String)

data class Me(
    val name: String,
    val ref: String,
    val balanceMinor: Long,
    val payees: List<Payee>,
    val recentPayees: List<Payee>,
    val billers: List<Biller>,
    val faceEnrolled: Boolean,
    val voiceEnrolled: Boolean,
    val typingEnrolled: Boolean,
    val authenticatorEnrolled: Boolean,
    val protection: String,
    val have: List<String>,
    val canAdd: List<String>,
    val frozen: Boolean,
    val dailyLimitMinor: Long,
    val sentTodayMinor: Long,
    val codeTo: String,
    /** True on a demo server, where the bank can show the customer the code it was handed instead of sending it. */
    val demoTools: Boolean = false,
    /** The customer's own "no extra checks up to this much a day" (paise); 0 = off. A raise may still be waiting out the bank's delay. */
    val noCheckMinor: Long = 0,
    val noCheckPendingMinor: Long? = null,
    val noCheckPendingFrom: Double? = null,
    val learning: Learning? = null,
    val profile: Answers? = null,
    /** Optional family helpers; null when the bank does not offer them. */
    val helpers: HelpersView? = null,
    /** False on a phone the bank has not verified for this account yet: it must be verified before anything else (see Screen.Device). */
    val deviceTrusted: Boolean = true,
)

/** A family member's phone the customer let help with payments. [state] is INVITED (code not yet used), WAITING (starts after the bank's delay) or ACTIVE. */
data class Helper(val id: String, val label: String, val state: String)
data class HelpersView(val max: Int, val helpers: List<Helper>)

/** What the customer chose to tell us at sign-up (bands, both optional) and the wording of each band. */
data class Answers(val declared: Boolean, val monthBand: Int?, val typicalBand: Int?, val monthLabels: List<String>, val typicalLabels: List<String>)

/** How far AMFA is from knowing this customer's habits. While [learning] they confirm payments with the phone's fingerprint or screen lock. */
data class Learning(val learning: Boolean, val verifiedPayments: Int, val moreAtLeast: Int?, val offerBiometrics: Boolean)

/** One payment or account change as the bank shows it to the customer (never the risk score or AMFA's decision). */
data class ActivityItem(
    val id: String,
    val kind: String,
    val title: String,
    val amountMinor: Long,
    val status: String,
    val detail: String?,
    val createdAt: Double,
    val payee: String,
    val initials: String,
    val checks: List<String> = emptyList(),
    val reason: String? = null,
    val scamWarning: Boolean = false,
    val reviewAfter: Boolean = false,
    val confirmedWith: List<String> = emptyList(),
    val canContinue: Boolean = false,
    val reported: Boolean = false,
    /** Set once, on a finished "add a helper": the code the family member's phone enters. */
    val helperCode: String? = null,
)

/** What the customer chooses: extra checks per risk level (LOW, MEDIUM, HIGH), the order they're asked in, face or voice. */
data class LadderChoice(val extras: Map<String, List<String>>, val order: List<String>, val preferBiometric: String?) {
    fun json(): JSONObject = JSONObject()
        .put("extras", JSONObject().also { o -> extras.forEach { (b, l) -> o.put(b, JSONArray(l)) } })
        .put("order", JSONArray(order)).put("preferBiometric", preferBiometric ?: JSONObject.NULL)
}

/** The customer's saved ladder and what the bank allows. [bankMinimum] is what each level always asks for, shown as locked. */
data class LadderView(
    val enabled: Boolean,
    val choice: LadderChoice,
    val bankMinimum: Map<String, List<String>>,
    val allowed: List<String>,
    val maxExtrasPerBand: Int,
    /** When a change that removes a check starts (seconds since 1970), or null when nothing is waiting. */
    val pendingFrom: Double?,
)

fun parseLadder(j: JSONObject): LadderView {
    fun levels(o: JSONObject?) = listOf("LOW", "MEDIUM", "HIGH").associateWith { o?.texts(it) ?: emptyList() }
    return LadderView(
        enabled = j.optBoolean("enabled", false),
        choice = LadderChoice(levels(j.optJSONObject("extras")), j.texts("order"), j.optNullable("preferBiometric")),
        bankMinimum = levels(j.optJSONObject("bankMinimum")), allowed = j.texts("allowed"),
        maxExtrasPerBand = j.optInt("maxExtrasPerBand", 2),
        pendingFrom = if (j.isNull("pendingFrom")) null else j.optDouble("pendingFrom"),
    )
}

/** Where AMFA's own API lives for one approval or one enrolment, and the single-use token for it. */
data class AmfaLink(val base: String, val token: String)

/** The bank's answer to starting a payment: [link] is null when AMFA needs no check for it. */
data class Started(val action: ActivityItem, val link: AmfaLink?) {
    val actionId get() = action.id
}

data class Settled(val action: ActivityItem, val balanceMinor: Long) {
    val status get() = action.status
    val detail get() = action.detail
}

private fun JSONObject.texts(key: String): List<String> =
    optJSONArray(key)?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()

/** A JSON null is not the text "null": org.json's optString returns that for a null value. */
private fun JSONObject?.optNullable(key: String): String? = if (this == null || isNull(key)) null else optString(key).ifEmpty { null }

fun parseAction(a: JSONObject): ActivityItem {
    val p = a.optJSONObject("payee")
    return ActivityItem(
        id = a.getString("id"), kind = a.optString("kind"), title = a.optString("title"),
        amountMinor = a.optLong("amountMinor"), status = a.optString("status"), detail = a.optNullable("detail"),
        createdAt = a.optDouble("createdAt", 0.0), payee = p?.optString("display") ?: "", initials = p?.optString("initials") ?: "",
        checks = a.texts("checks"), reason = a.optNullable("reason"), scamWarning = a.optBoolean("scamWarning", false),
        reviewAfter = a.optBoolean("reviewAfter", false), confirmedWith = a.texts("confirmedWith"),
        canContinue = a.optBoolean("canContinue", false), reported = a.optBoolean("reported", false),
        helperCode = a.optNullable("helperCode"),
    )
}

private fun parsePayees(arr: JSONArray?): List<Payee> =
    arr?.let { (0 until it.length()).map { i -> it.getJSONObject(i).let { p -> Payee(p.getString("ref"), p.optString("display"), p.optString("initials")) } } } ?: emptyList()

class BankApi(
    private val http: Http,
    private val baseUrl: () -> String,
    private val deviceId: () -> String,
) {
    private fun url(path: String) = baseUrl().trimEnd('/') + path

    fun register(username: String, name: String, phone: String, email: String, password: String) {
        call(http, "POST", url("/api/register"), JSONObject()
            .put("username", username).put("name", name).put("phone", phone)
            .put("email", email).put("password", password).put("deviceId", deviceId()))
    }

    fun login(username: String, password: String) {
        call(http, "POST", url("/api/login"), JSONObject().put("username", username).put("password", password))
    }

    fun logout() {
        call(http, "POST", url("/api/logout"), JSONObject())
    }

    /** Cheap reachability check: the bank serves its page config to anyone. */
    fun ping() {
        call(http, "GET", url("/assets/config.json"))
    }

    fun me(): Me {
        val j = call(http, "GET", url("/api/me?deviceId=" + deviceId()))
        val prot = j.optJSONObject("protection")
        val billers = j.optJSONArray("billers")
        return Me(
            name = j.optString("name"), ref = j.optString("ref"), balanceMinor = j.optLong("balance"),
            payees = parsePayees(j.optJSONArray("payees")), recentPayees = parsePayees(j.optJSONArray("recentPayees")),
            billers = billers?.let { (0 until it.length()).map { i -> it.getJSONObject(i).let { b -> Biller(b.getString("ref"), b.optString("display")) } } } ?: emptyList(),
            faceEnrolled = j.optJSONObject("enrolled")?.optString("FACE") == "ENROLLED",
            voiceEnrolled = j.optJSONObject("enrolled")?.optString("VOICE") == "ENROLLED",
            typingEnrolled = j.optJSONObject("enrolled")?.optString("UEBA") == "ENROLLED",
            authenticatorEnrolled = j.optJSONObject("enrolled")?.optBoolean("OTP_TOTP", false) ?: false,
            protection = prot?.optString("level") ?: "", have = prot?.texts("have") ?: emptyList(), canAdd = prot?.texts("canAdd") ?: emptyList(),
            frozen = j.optBoolean("frozen", false), dailyLimitMinor = j.optLong("dailyLimit"), sentTodayMinor = j.optLong("sentToday"),
            codeTo = j.optString("codeTo"), demoTools = j.optBoolean("demoTools", false),
            noCheckMinor = j.optJSONObject("noCheck")?.optLong("limit") ?: 0,
            noCheckPendingMinor = j.optJSONObject("noCheck")?.let { if (it.isNull("pending")) null else it.optLong("pending") },
            noCheckPendingFrom = j.optJSONObject("noCheck")?.let { if (it.isNull("pendingFrom")) null else it.optDouble("pendingFrom") },
            profile = j.optJSONObject("profile")?.let { p ->
                fun labels(k: String) = p.optJSONArray(k)?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList()
                Answers(p.optBoolean("declared"), if (p.isNull("monthBand")) null else p.optInt("monthBand"),
                    if (p.isNull("typicalBand")) null else p.optInt("typicalBand"), labels("monthLabels"), labels("typicalLabels"))
            },
            deviceTrusted = j.optBoolean("deviceTrusted", true),
            helpers = j.optJSONObject("helpers")?.takeIf { it.optBoolean("enabled", false) }?.let { h ->
                val arr = h.optJSONArray("helpers")
                HelpersView(h.optInt("max", 2), arr?.let { a -> (0 until a.length()).map { i -> a.getJSONObject(i).let { x -> Helper(x.getString("id"), x.optString("label"), x.optString("state")) } } } ?: emptyList())
            },
            learning = j.optJSONObject("learning")?.takeIf { it.optBoolean("enabled", false) }?.let {
                Learning(it.optString("phase") == "LEARNING", it.optInt("verifiedPayments"),
                    it.optJSONObject("progress")?.let { p -> if (p.isNull("moreAtLeast")) null else p.optInt("moreAtLeast") }, it.optBoolean("offerBiometrics"))
            },
        )
    }

    /** On a demo server: the latest code the bank was handed for this customer, or null if there is none yet. */
    fun demoCode(): String? = call(http, "GET", url("/api/demo/code")).let { if (it.isNull("code")) null else it.optString("code").ifEmpty { null } }

    /** Asks the bank to have AMFA open an enrolment for this customer: "FACE", "VOICE" or "UEBA" (typing). */
    fun startSetup(factor: String): AmfaLink =
        parseAmfaLink(call(http, "POST", url("/api/amfa/enrol"), JSONObject().put("factors", JSONArray().put(factor))).getString("url"))

    fun startFaceSetup(): AmfaLink = startSetup("FACE")

    /** A phone has a camera, a microphone and a touchscreen; it declares them so AMFA can plan face, voice and typing checks. */
    private fun start(kind: String, body: JSONObject): Started {
        val j = call(http, "POST", url("/api/actions/$kind"), body
            .put("deviceId", deviceId()).put("camera", true).put("microphone", true).put("pointer", false).put("touch", true))
        val link = if (j.isNull("challengeUrl")) null else parseAmfaLink(j.getString("challengeUrl"))
        return Started(parseAction(j.getJSONObject("action")), link)
    }

    fun startTransfer(payeeRef: String, amountRupees: Double) =
        start("transfer", JSONObject().put("payeeRef", payeeRef).put("amountRupees", amountRupees))

    fun startBill(billerRef: String, amountRupees: Double) =
        start("bill", JSONObject().put("billerRef", billerRef).put("amountRupees", amountRupees))

    fun ladder(): LadderView = parseLadder(call(http, "GET", url("/api/check-ladder")))

    /** Adding checks or reordering saves at once. A change that takes a check away throws ApiException(409, "needs-checks"):
     *  run [startLadder] instead, a checked account change like a payment. */
    fun saveLadder(c: LadderChoice): LadderView = parseLadder(call(http, "PUT", url("/api/check-ladder"), c.json()))

    fun startLadder(c: LadderChoice) = start("ladder", c.json())

    /** Sets the customer's own no-extra-check limit. It is a checked account change, like a payment: AMFA decides the checks. */
    fun startNoCheck(rupees: Double) = start("nocheck", JSONObject().put("limitRupees", rupees))

    /** Verifies this phone for the account: a checked account change, so AMFA decides the checks. */
    fun startDevice() = start("device", JSONObject())

    /** Starts adding a family helper (optional): a checked account change, like the limit. The code comes back when it is done. */
    fun startHelper(label: String) = start("helper", JSONObject().put("label", label))

    /** Run on the family member's phone, signed in as the customer: the code from the customer's own phone makes this phone a helper. */
    fun redeemHelper(code: String) {
        call(http, "POST", url("/api/helpers/redeem"), JSONObject().put("code", code).put("deviceId", deviceId()))
    }

    /** Removing a helper only lowers trust, so being signed in is enough. */
    fun removeHelper(id: String) {
        call(http, "DELETE", url("/api/helpers/$id"))
    }

    /** The sign-up questions: each answer is a band, either may be left out. */
    fun saveAnswers(monthBand: Int?, typicalBand: Int?) {
        call(http, "POST", url("/api/profile"), JSONObject().put("monthBand", monthBand ?: JSONObject.NULL).put("typicalBand", typicalBand ?: JSONObject.NULL))
    }

    fun removeAnswers() {
        call(http, "DELETE", url("/api/profile"))
    }

    /** Turning it off only adds checks, so it needs nothing beyond being signed in. */
    fun removeNoCheck() {
        call(http, "DELETE", url("/api/nocheck-limit"))
    }

    /** The bank asks AMFA how the approval ended, applies the payment only on a verified proof, and says what happened. */
    fun complete(actionId: String): Settled {
        val j = call(http, "POST", url("/api/actions/$actionId/complete"), JSONObject())
        return Settled(parseAction(j.getJSONObject("action")), j.optLong("balance"))
    }

    fun cancel(actionId: String) {
        call(http, "POST", url("/api/actions/$actionId/cancel"), JSONObject())
    }

    fun activity(): List<ActivityItem> {
        val arr = call(http, "GET", url("/api/activity")).optJSONArray("activity") ?: return emptyList()
        return (0 until arr.length()).map { parseAction(arr.getJSONObject(it)) }
    }
}

/** `http://host:8040/hosted/challenge?t=demo-bank&embed=1#token=abc` -> base `http://host:8040`, token `abc`. */
fun parseAmfaLink(url: String): AmfaLink {
    val token = url.substringAfter('#', "").split('&').firstOrNull { it.startsWith("token=") }?.removePrefix("token=")
        ?: throw ApiException(0, "The bank sent a verification link without a token.")
    val scheme = url.substringBefore("://", "")
    val authority = url.substringAfter("://").substringBefore('/').substringBefore('?').substringBefore('#')
    if (scheme.isEmpty() || authority.isEmpty()) throw ApiException(0, "The bank sent a malformed verification link.")
    return AmfaLink("$scheme://$authority", token)
}

// ---------------------------------------------------------------- AMFA customer API (/c/v1)

/** The secret of an authenticator setup, and the otpauth:// link that opens it in an authenticator app. */
data class TotpSetup(val otpauthUri: String, val secret: String)

/** What the customer still has to do for the factor this link asked for; [behaviour] is the typing phrase and trace. */
data class EnrollState(
    val consentRequired: Boolean, val consentVersion: String, val enrolled: Map<String, Boolean>, val behaviour: Behaviour?,
    val otpMethods: List<String> = emptyList(),
) {
    val faceEnrolled get() = enrolled["FACE"] == true
}

/** The typing setup script: type [phrase] [repetitions] times; on a phone also trace [shape] [tracesRequired] times. */
data class Behaviour(val phrase: String, val repetitions: Int, val shape: List<Pair<Double, Double>>, val tracesRequired: Int)

/**
 * One check AMFA asks for. FACE: [action] (TURN_LEFT or TURN_RIGHT), [frames], [intervalMs]. OTP: [mode] ("totp" or
 * "delivered"), [sentTo]. VOICE: [prompt] to read aloud for [minSeconds] to [maxSeconds]. UEBA: [phrase] to type and,
 * when [shape] is given, a line to trace; [input] says which kind of device's template it is compared with.
 */
data class AmfaChallenge(
    val id: String, val factor: String, val action: String?, val frames: Int, val intervalMs: Long, val mode: String?, val sentTo: String?,
    val prompt: String? = null, val minSeconds: Int = 3, val maxSeconds: Int = 10,
    val phrase: String? = null, val shape: List<Pair<Double, Double>>? = null, val input: String? = null,
    /** For the device check: the text the phone's key signs. */
    val message: String? = null,
)

data class SessionState(val status: String, val amount: String, val payee: String, val steps: List<String>, val challenge: AmfaChallenge?, val sessionId: String = "")

/** What AMFA said about the attempt itself; [session] is where the approval stands now. */
data class Submitted(val factorStatus: String, val retry: Boolean, val guidance: String?, val session: SessionState)

/**
 * [secure] sends pictures, recordings and typing as end-to-end boxes to AMFA's key (see [E2E]). It fails closed: when the key
 * cannot be fetched, or is not the one pinned for this server, nothing biometric is sent.
 */
class AmfaApi(private val http: Http, private val link: AmfaLink, private val secure: Boolean = false, private val pins: PinStore? = null) {
    private fun url(path: String) = link.base.trimEnd('/') + "/c/v1" + path

    private val serverKey: E2EKey by lazy {
        val j = try { call(http, "GET", url("/e2e-key")) } catch (e: ApiException) {
            // an older server has no such endpoint; say so instead of a bare "Not Found", and still send nothing
            if (e.status == 404) throw ApiException(404, "This server is older than the app and cannot take encrypted uploads. Ask whoever runs it to update it.", "E2E_UNSUPPORTED")
            throw e
        }
        val k = E2EKey(j.getString("kid"), j.getString("publicKey"), j.getString("fingerprint"))
        if (!E2E.consistent(k)) throw ApiException(0, "The server's encryption key is not valid, so nothing was sent.", "E2E_KEY_INVALID")
        val pinned = pins?.pin(link.base)
        if (pinned == null) pins?.setPin(link.base, k.fingerprint)
        else if (pinned != k.fingerprint) throw ApiException(0, "The server's encryption key changed, so nothing was sent. If you did not expect this, do not continue.", "E2E_KEY_CHANGED")
        k
    }

    /** The body for a biometric submission: the box when [secure], otherwise the plain payload. */
    private fun sealed(payload: JSONObject, aad: String): JSONObject =
        if (!secure) payload else JSONObject().put("e2e", E2E.encrypt(serverKey, payload.toString(), aad))

    private fun enrolAad(factor: String) = "enroll|${E2E.sha256Hex(link.token.toByteArray())}|$factor"

    fun enrollmentState(): EnrollState {
        val j = call(http, "GET", url("/enrollment"), token = link.token)
        val consent = j.optJSONObject("consent")
        val done = j.optJSONObject("enrolled")
        val b = j.optJSONObject("behaviour")
        return EnrollState(consent?.optBoolean("required", true) ?: true, consent?.optString("version") ?: "",
            listOf("FACE", "VOICE", "UEBA", "OTP").associateWith { done?.optBoolean(it, false) ?: false },
            b?.let { Behaviour(it.optString("phrase"), it.optInt("repetitions", 10), parseShape(it.optJSONArray("shape")) ?: emptyList(), it.optInt("shapeTracesRequired", 4)) },
            j.optJSONArray("otpMethods")?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList())
    }

    fun consent(version: String) {
        call(http, "POST", url("/enrollment/consent"), JSONObject().put("accepted", true).put("version", version), link.token)
    }

    /** Returns null when the face was enrolled, otherwise AMFA's reason (for example LIVENESS_NOT_ESTABLISHED). */
    fun enrollFace(frames: List<String>): String? {
        val j = call(http, "POST", url("/enrollment/face"), sealed(JSONObject().put("frames", JSONArray(frames)), enrolAad("FACE")), link.token)
        return if (j.optBoolean("enrolled", false)) null else j.optString("reason", "REJECTED")
    }

    /** Voice setup: three clips as base64 WAV. Null when enrolled, otherwise AMFA's reason. */
    fun enrollVoice(clips: List<String>): String? {
        val j = call(http, "POST", url("/enrollment/voice"), sealed(JSONObject().put("samples", JSONArray(clips)), enrolAad("VOICE")), link.token)
        return if (j.optBoolean("enrolled", false)) null else j.optString("reason", "REJECTED")
    }

    /** Typing setup: [samples] of key events, plus (on a phone) the traced lines and what drew them. */
    fun enrollBehaviour(samples: List<JSONArray>, traces: List<JSONArray>, input: String): String? {
        val body = JSONObject().put("keystrokeSamples", JSONArray(samples)).put("shapeTraces", JSONArray(traces)).put("input", input)
            .put("shapePointerTypes", JSONArray(traces.map { if (input == "touch") "touch" else "mouse" }))
        val j = call(http, "POST", url("/enrollment/behaviour"), sealed(body, enrolAad("UEBA")), link.token)
        return if (j.optBoolean("enrolled", false)) null else j.optString("reason", "REJECTED")
    }

    /** Starts an authenticator-app setup: the secret to type or open in the app. */
    fun totpStart(): TotpSetup {
        val j = call(http, "POST", url("/enrollment/totp/start"), JSONObject(), link.token)
        return TotpSetup(j.getString("otpauthUri"), j.getString("secret"))
    }

    /** Confirms the app by the 6-digit code it shows. */
    fun totpConfirm(code: String) {
        call(http, "POST", url("/enrollment/totp/confirm"), JSONObject().put("code", code), link.token)
    }

    /** Sends a fresh emailed or texted code and returns the session with its new challenge. */
    fun resendCode(): SessionState = parseSession(call(http, "POST", url("/session/otp/resend"), JSONObject(), link.token))

    /** Hands AMFA the public half of the phone's key, so later payments can be confirmed by its signature. */
    fun enrollDevice(deviceId: String, publicJwk: JSONObject) {
        call(http, "POST", url("/enrollment/device"), JSONObject().put("deviceId", deviceId).put("publicJwk", publicJwk), link.token)
    }

    fun enrollComplete() {
        call(http, "POST", url("/enrollment/complete"), JSONObject(), link.token)
    }

    private var sessionId = ""

    fun session(): SessionState = parseSession(call(http, "GET", url("/session"), token = link.token)).also { sessionId = it.sessionId }

    fun submit(factor: String, challengeId: String, payload: JSONObject): Submitted {
        // one-time codes and the device signature stay plain (neither is biometric); everything else goes as a box bound to this session and challenge
        val body = if (factor == "OTP" || factor == "DEVICE") payload else {
            if (secure && sessionId.isEmpty()) session()
            sealed(payload, "$sessionId|$factor|$challengeId")
        }
        val j = call(http, "POST", url("/session/factors/$factor"),
            JSONObject().put("challengeId", challengeId).put("payload", body), link.token)
        val r = j.optJSONObject("result")
        return Submitted(r?.optString("status") ?: "", r?.optBoolean("retry", false) ?: false,
            r.optNullable("guidance"), parseSession(j.getJSONObject("state")))
    }
}

fun parseSession(j: JSONObject): SessionState {
    val approving = j.optJSONObject("approving")
    val steps = j.optJSONArray("steps")
    val ch = j.optJSONObject("challenge")
    val p = ch?.optJSONObject("params")
    return SessionState(
        sessionId = j.optString("sessionId"),
        status = j.optString("status"),
        amount = approving?.optString("amount") ?: "",
        payee = approving?.optString("payee") ?: "",
        steps = steps?.let { a -> (0 until a.length()).map { a.getJSONObject(it).optString("factor") } } ?: emptyList(),
        challenge = ch?.let {
            AmfaChallenge(it.getString("challengeId"), it.optString("factor"), p.optNullable("action"),
                p?.optInt("frames", 20) ?: 20, p?.optLong("intervalMs", 150) ?: 150, p.optNullable("mode"),
                p.optNullable("sentTo"),
                prompt = p.optNullable("prompt"), minSeconds = p?.optInt("minSeconds", 3) ?: 3, maxSeconds = p?.optInt("maxSeconds", 10) ?: 10,
                phrase = p.optNullable("phrase"), shape = parseShape(p?.optJSONArray("shape")), input = p.optNullable("input"),
                message = p.optNullable("message"))
        },
    )
}

private fun parseShape(a: JSONArray?): List<Pair<Double, Double>>? =
    a?.let { arr -> (0 until arr.length()).map { arr.getJSONArray(it).let { pt -> pt.getDouble(0) to pt.getDouble(1) } } }
