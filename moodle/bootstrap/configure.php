<?php
/**
 * Configure the Northstar demonstration site and register LearnOps.
 *
 * Run inside the Moodle container after install:
 *   php /bootstrap/configure.php
 *
 * Moodle remains the system of record for courses, enrolments, and the gradebook.
 * This script does not copy LearnOps grades into Moodle by itself.
 */

define('CLI_SCRIPT', true);

$root = getenv('MOODLE_ROOT') ?: '/var/www/html';
require($root . '/config.php');
require_once($CFG->libdir . '/clilib.php');
require_once($CFG->dirroot . '/user/lib.php');
require_once($CFG->dirroot . '/course/lib.php');
require_once($CFG->dirroot . '/enrol/manual/lib.php');
require_once($CFG->dirroot . '/mod/lti/locallib.php');

$learnopsBrowser = getenv('LEARNOPS_PUBLIC_BASE_URL') ?: 'http://localhost:5173';
$learnopsServer = getenv('LEARNOPS_INTERNAL_BASE_URL') ?: 'http://backend:8000';
$bootstrapToken = getenv('LEARNOPS_BOOTSTRAP_TOKEN') ?: 'local-bootstrap-token';

function learnops_user(string $username, string $firstname, string $lastname, string $email, string $password): int {
    global $CFG, $DB;
    $existing = $DB->get_record('user', ['username' => $username, 'mnethostid' => $CFG->mnet_localhost_id]);
    if ($existing) {
        return (int) $existing->id;
    }
    $user = (object) [
        'username' => $username,
        'password' => $password,
        'firstname' => $firstname,
        'lastname' => $lastname,
        'email' => $email,
        'auth' => 'manual',
        'confirmed' => 1,
        'mnethostid' => $CFG->mnet_localhost_id,
    ];
    return (int) user_create_user($user);
}

function learnops_course(string $shortname, string $fullname): stdClass {
    global $DB;
    $existing = $DB->get_record('course', ['shortname' => $shortname]);
    if ($existing) {
        return $existing;
    }
    return create_course((object) [
        'fullname' => $fullname,
        'shortname' => $shortname,
        'category' => 1,
        'format' => 'topics',
        'summary' => 'Northstar demonstration course. LearnOps is added as an external tool.',
    ]);
}

function learnops_enrol(int $courseid, int $userid, string $roleshortname): void {
    global $DB;
    $roleid = (int) $DB->get_field('role', 'id', ['shortname' => $roleshortname], MUST_EXIST);
    $plugin = enrol_get_plugin('manual');
    $instance = $DB->get_record('enrol', ['courseid' => $courseid, 'enrol' => 'manual'], '*', MUST_EXIST);
    if (!$plugin || is_enrolled(context_course::instance($courseid), $userid)) {
        return;
    }
    $plugin->enrol_user($instance, $userid, $roleid);
}

$password = 'Learnops-demo-1';
$teacher = learnops_user('amira', 'Amira', 'Shah', 'amira@northstar.test', $password);
$student = learnops_user('imani', 'Imani', 'Abebe', 'imani@northstar.test', $password);
$courses = [
    learnops_course('DA101', 'Introduction to Data Analytics'),
    learnops_course('PY201', 'Python for Business'),
    learnops_course('FT301', 'Financial Technology Foundations'),
    learnops_course('DS401', 'Digital Systems and Security'),
];
foreach ($courses as $course) {
    learnops_enrol((int) $course->id, $teacher, 'editingteacher');
    learnops_enrol((int) $course->id, $student, 'student');
}

$existing = $DB->get_record_select('lti_types', "name = :name AND " . $DB->sql_compare_text('baseurl') . " = " . $DB->sql_compare_text(':baseurl'), [
    'name' => 'LearnOps',
    'baseurl' => $learnopsBrowser . '/lti/launch',
]);

if ($existing) {
    $typeid = (int) $existing->id;
    $clientid = $existing->clientid;
} else {
    $clientid = 'learnops' . random_string(12);
    $type = (object) [
        'name' => 'LearnOps',
        'baseurl' => $learnopsBrowser . '/lti/launch',
        'ltiversion' => '1.3.0',
        'clientid' => $clientid,
        'course' => 1,
        'coursevisible' => LTI_COURSEVISIBLE_ACTIVITYCHOOSER,
        'state' => LTI_TOOL_STATE_CONFIGURED,
        'description' => 'LearnOps activities, assessment, and learning analytics.',
    ];
    $config = [
        'lti_ltiversion' => '1.3.0',
        'lti_keytype' => 'JWK_KEYSET',
        // Moodle's server fetches this URL. The browser uses the login and redirect URLs.
        'lti_publickeyset' => $learnopsServer . '/lti/jwks',
        'lti_initiatelogin' => $learnopsBrowser . '/lti/login',
        'lti_redirectionuris' => $learnopsBrowser . '/lti/launch',
        'lti_launchcontainer' => LTI_LAUNCH_CONTAINER_WINDOW,
        'lti_sendname' => LTI_SETTING_ALWAYS,
        'lti_sendemailaddr' => LTI_SETTING_NEVER,
        'lti_acceptgrades' => LTI_SETTING_ALWAYS,
        'lti_contentitem' => '1',
        'ltiservice_gradesynchronization' => '2',
        'ltiservice_memberships' => '1',
    ];
    $typeid = (int) lti_add_type($type, $config);
}

// Moodle sends the tool type id as the deployment id for a manually configured tool.
$deployment = (string) $typeid;
$registration = [
    'name' => 'Northstar Moodle',
    'issuer' => $CFG->wwwroot,
    'client_id' => $clientid,
    'deployment_id' => $deployment,
    'auth_login_url' => $CFG->wwwroot . '/mod/lti/auth.php',
    'token_url' => $CFG->wwwroot . '/mod/lti/token.php',
    'jwks_url' => $CFG->wwwroot . '/mod/lti/certs.php',
];

$context = stream_context_create([
    'http' => [
        'method' => 'POST',
        'header' => "Content-Type: application/json\r\nX-Bootstrap-Token: {$bootstrapToken}\r\n",
        'content' => json_encode($registration),
        'timeout' => 15,
        'ignore_errors' => true,
    ],
]);
$endpoint = $learnopsServer . '/api/v1/platforms';
$result = file_get_contents($endpoint, false, $context);
echo "LearnOps tool type {$typeid}, client {$clientid}, deployment {$deployment}\n";
echo "Registration response: {$result}\n";
echo "Instructor: amira / {$password}\n";
echo "Learner: imani / {$password}\n";
echo "Open {$CFG->wwwroot} and add LearnOps from the activity chooser in DA101.\n";
