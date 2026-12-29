require "json"
require "tmpdir"
require "fileutils"
require "ostruct"
require_relative "../../native-ios/fastlane/adhoc_helpers"

$lanes = {}
$calls = []
$targets = []

class HarnessUI
  def user_error!(message); raise IOSAdHoc::Error, message; end
  def message(*)
    # Stub that discards Fastlane informational messages during tests.
  end
  def important(*)
    # Stub that discards Fastlane warning messages during tests.
  end
  def success(*)
    # Stub that discards Fastlane success messages during tests.
  end
end
UI = HarnessUI.new

class Harness
  def default_platform(*)
    # Stub that ignores the platform declaration; lanes are stored globally.
  end
  def platform(_name); yield; end
  def desc(*)
    # Stub that ignores lane descriptions, which tests do not need.
  end
  def lane(name, &block); $lanes[name] = block; end

  def method_missing(name, *args, **kwargs, &_block)
    options = args.first.is_a?(Hash) ? args.first : kwargs
    $calls << [name.to_s, options]
    case name
    when :app_store_connect_api_key
      { "key_id" => "test" }
    when :match
      return if ENV["TEST_MISSING_PROFILES"] == "1"
      options[:app_identifier].each do |bundle|
        ENV["sigh_#{bundle}_adhoc_profile-name"] = "match AdHoc #{bundle}"
        ENV["sigh_#{bundle}_adhoc_profile-path"] = File.join(ENV["TEST_DIR"], "#{bundle}.mobileprovision")
      end
    when :build_app
      File.write(File.join(options[:output_directory], options[:output_name]), "ipa")
    when :update_code_signing_settings, :setup_ci
      nil
    when :get_version_number
      "1.3.65"
    when :latest_testflight_build_number
      600
    else
      raise ArgumentError, "Unexpected Fastlane action: #{name}"
    end
  end

  def respond_to_missing?(*); true; end
end

class FakeConfig
  attr_accessor :name, :build_settings
  def initialize(settings); @name = "Release"; @build_settings = settings; end
end
class FakeTarget
  attr_accessor :name, :product_type, :build_configurations
  def initialize(name, type, bundle)
    @name = name
    @product_type = "com.apple.product-type.#{type}"
    @build_configurations = [FakeConfig.new({
      "PRODUCT_BUNDLE_IDENTIFIER" => bundle,
      "CURRENT_PROJECT_VERSION" => "452",
      "MAIN_ID" => "com.igorganapolsky.randomtimer"
    })]
  end
end
class FakeProject
  attr_accessor :native_targets, :build_configurations
  def initialize
    @build_configurations = [FakeConfig.new({})]
    @native_targets = [
      FakeTarget.new("RandomTimer", "application", "com.igorganapolsky.randomtimer"),
      FakeTarget.new("RandomTimerWidgetExtension", "app-extension", "com.igorganapolsky.randomtimer.widget"),
      FakeTarget.new("RandomTimerWatch", "application.watchapp2", "$(MAIN_ID).watchkitapp"),
      FakeTarget.new("RandomTimerWatchWidget", "app-extension", "com.igorganapolsky.randomtimer.watchkitapp.widget"),
      FakeTarget.new("RandomTimerTests", "bundle.unit-test", "com.igorganapolsky.randomtimer.tests"),
      FakeTarget.new("RandomTimerUITests", "bundle.ui-testing", "com.igorganapolsky.randomtimer.uitests")
    ]
  end
  def save
    # Stub that leaves the in-memory project changes available for assertions.
  end
end

$project = FakeProject.new
root = ARGV.fetch(0)
IOSAdHoc.define_singleton_method(:open_project) { $project }
IOSAdHoc.define_singleton_method(:helper) do |*args, input: nil|
  $calls << ["helper:" + args.first, { args: args.drop(1), input: input }]
end

harness = Harness.new
fastfile = File.join(root, "native-ios/fastlane/Fastfile")
harness.instance_eval(File.read(fastfile), fastfile)
error = nil
begin
  ARGV.fetch(1) == "provision" ? harness.instance_exec(&$lanes.fetch(:provision_adhoc)) :
    harness.instance_exec({}, &$lanes.fetch(:firebase_adhoc))
rescue => e
  error = e.message
end
puts JSON.generate({
  error: error,
  calls: $calls,
  builds: $project.native_targets.to_h { |t| [t.name, t.build_configurations.first.build_settings["CURRENT_PROJECT_VERSION"]] }
})
